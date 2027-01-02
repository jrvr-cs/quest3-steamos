"""Headless command entry point for the packaged app (JSON Lines protocol v1).

No GUI imports, network access or device discovery occur until a command runs.
See docs/Backend.md for the commands and confirmation protocol.
"""

import argparse
import contextlib
import importlib
import json
import os
import pathlib
import queue
import re
import sys
import threading
import traceback


MODELS = {"Quest3": "eureka", "Quest3S": "panther"}
OPERATIONS = {
    "Quest3": ["download-parts", "prepare", "backup", "boot"],
    "Quest3S": ["download-parts", "backup"],
}


class Cancelled(Exception):
    pass


class Protocol:
    def __init__(self, output, answers):
        self.output, self.answers = output, answers
        self.lock = threading.Lock()
        self.sequence = 0
        self.stop = threading.Event()
        self.responses = None
        self.link = None

    def listen(self, stream):
        """A separate pipe reader lets the app stop a long-running disk session."""
        self.responses = queue.Queue()

        def read():
            try:
                with stream:
                    while True:
                        line = stream.readline(65537)
                        if not line or len(line) > 65536:
                            break
                        response = json.loads(line)
                        if response == {"event": "cancel"}:
                            break
                        self.responses.put(line)
            except (OSError, ValueError):
                pass
            self.stop.set()
            self.responses.put(None)
            if self.link is not None:
                self.link.shutdown()

        threading.Thread(target=read, daemon=True).start()

    def emit(self, event, **values):
        with self.lock:
            self.output.write(json.dumps({"protocol": 1, "event": event, **values}) + "\n")
            self.output.flush()

    def confirm(self, message):
        self.sequence += 1
        identity = self.sequence
        self.emit("confirmation", id=identity, message=message)
        line = self.answers.readline(65537) if self.responses is None else self.responses.get()
        if self.stop.is_set():
            raise Cancelled("Operation stopped")
        if not line or len(line) > 65536:
            raise ValueError("Confirmation response missing or too long")
        answer = json.loads(line)
        if (not isinstance(answer, dict) or answer.get("event") != "confirm"
                or type(answer.get("id")) is not int or answer["id"] != identity
                or type(answer.get("accepted")) is not bool):
            raise ValueError("Invalid confirmation response")
        return answer["accepted"]


class Phone:
    """The existing setup callbacks, without a Tk window or implicit approval."""

    def __init__(self, protocol):
        self.protocol = protocol
        self.stop = protocol.stop
        self.link = None
        self.step = None

    def say(self, text):
        self.protocol.emit("message", step=self.step, message=str(text))

    def progress(self, done, total):
        self.protocol.emit("progress", step=self.step, completed=done, total=total)

    def confirm(self, text):
        return self.protocol.confirm(text)

    def spell(self, text, word):
        # Destructive installation commands are deliberately not exposed.
        raise ValueError("Typed destructive confirmations are not supported by this backend")

    def running(self, link):
        self.link = self.protocol.link = link
        if self.stop.is_set():
            link.shutdown()
        else:
            self.protocol.emit("running")


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def parser():
    result = Parser(description=__doc__)
    commands = result.add_subparsers(dest="command", required=True, parser_class=Parser)
    commands.add_parser("capabilities", help="report supported commands without accessing a device")
    for command in ("download-parts", "prepare", "backup", "boot"):
        child = commands.add_parser(command)
        child.add_argument("--model", choices=MODELS, required=True)
        if command == "download-parts":
            child.add_argument("--release", required=True)
            child.add_argument("--destination", type=pathlib.Path)
        if command == "backup":
            child.add_argument("--destination", type=pathlib.Path, required=True,
                               help="parent folder for timestamped backups")
    return result


@contextlib.contextmanager
def selected_model(setup, model):
    """Narrow legacy discovery to the requested model, including backup discovery."""
    original = setup.headset
    device = MODELS[model]

    def selected(devices=("eureka",)):
        if device not in devices:
            raise ValueError(f"This operation does not support {model}")
        found, wrong = original((device,))
        if found and found.get("device") != device:
            raise ValueError(f"Connected headset does not match {model}")
        return found, wrong

    setup.headset = selected
    try:
        yield
    finally:
        setup.headset = original


def execute(args, protocol, load=importlib.import_module):
    if args.command == "capabilities":
        protocol.emit("capabilities", models={model: {
            "device": MODELS[model], "commands": commands,
            "experimental": ["backup"] if model == "Quest3S" else [],
        } for model, commands in OPERATIONS.items()})
        return
    if args.command not in OPERATIONS[args.model]:
        raise ValueError(f"{args.command} is not supported for {args.model}")
    if args.command == "download-parts":
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", args.release):
            raise ValueError("Release must be a tag name without URL or path separators")
        downloads = load("download_parts")
        phone = Phone(protocol)
        phone.step = "download-parts"

        def save(address, target, checksum=None):
            phone.say(f"Downloading {target.name}")
            downloads.valve.save(address, target, phone.progress, checksum=checksum, stop=phone.stop)

        folder = args.destination.resolve() if args.destination else downloads.FOLDERS[args.model]
        try:
            downloads.download(args.model, args.release, folder, save=save)
        except Exception as error:
            if phone.stop.is_set():
                raise Cancelled("Download stopped") from error
            raise
        return
    setup = load("setup_steps")
    phone = Phone(protocol)
    try:
        with selected_model(setup, args.model):
            if args.command == "prepare":
                for title, _, ready, work in setup.STEPS:
                    if phone.stop.is_set():
                        raise Cancelled("Preparation stopped")
                    phone.step = title
                    if ready():
                        protocol.emit("step", step=title, status="ready")
                        continue
                    protocol.emit("step", step=title, status="running")
                    work(phone)
                    if phone.stop.is_set():
                        raise KeyboardInterrupt
                    if not ready():
                        raise ValueError(f"Preparation did not produce the required files: {title}")
                    protocol.emit("step", step=title, status="ready")
            elif args.command == "backup":
                phone.step = "backup"
                setup.back_up(phone, destination=args.destination.resolve())
            else:
                phone.step = "boot"
                if setup.missing():
                    raise ValueError("Preparation is incomplete; run prepare first")
                setup.start(phone)
    except BaseException as error:
        interrupted = phone.stop.is_set()
        phone.stop.set()
        if phone.link is not None:
            # Keep the original failure if cleanup also fails.
            with contextlib.suppress(Exception):
                phone.link.shutdown()
        if interrupted or isinstance(error, setup.valve.Stopped):
            raise Cancelled("Operation cancelled") from None
        raise


def main(arguments=None, output=None, answers=None, load=importlib.import_module):
    protocol = Protocol(output if output is not None else sys.stdout,
                        answers if answers is not None else sys.stdin)
    command = None
    try:
        args = parser().parse_args(arguments)
        command = args.command
        protocol.emit("started", command=command, model=getattr(args, "model", None))
        if answers is None and os.environ.get("Q3S_BACKEND_CONTROL") == "1" and command != "capabilities":
            protocol.listen(os.fdopen(os.dup(sys.stdin.fileno()), "rb"))
        # Legacy code prints diagnostics. Reserve stdout exclusively for protocol events.
        with contextlib.redirect_stdout(sys.stderr):
            execute(args, protocol, load)
        if protocol.stop.is_set():
            raise Cancelled("Operation stopped")
        protocol.emit("complete", command=command)
        return 0
    except KeyboardInterrupt:
        protocol.emit("cancelled", command=command, message="Operation interrupted")
        return 130
    except Cancelled as error:
        protocol.emit("cancelled", command=command, message=str(error))
        return 130
    except Exception as error:
        traceback.print_exc(file=sys.stderr)
        protocol.emit("error", command=command, message=str(error))
        return 1
    except SystemExit as error:
        if error.code in (None, 0):
            return 0
        protocol.emit("error", command=command, message=str(error))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
