import gzip
import io
import pathlib
import random
import re
import struct
import sys
import tarfile
import tempfile
import unittest
import zlib
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import boot
import image


def kernel_parts(folder, extra=(), guard=image.GUARD):
    version = "5.10.252-test"
    kernel = bytearray(8192)
    kernel[56:60] = b"ARMd"
    title = b"Linux version " + version.encode() + b" test"
    kernel[100:100 + len(title)] = title
    (folder / "Image-Quest3").write_bytes(kernel)
    names = sorted((image.words("quest3-modules.txt") - image.words("quest3-left-out.txt")) | set(extra))
    with tarfile.open(folder / "modules-Quest3.tar.gz", "w:gz") as archive:
        def add(name, data):
            item = tarfile.TarInfo(f"lib/modules/{version}/{name}")
            item.size = len(data)
            archive.addfile(item, io.BytesIO(data))
        for name in names:
            add(f"kernel/{name}.ko", b"vermagic=" + version.encode() + b" SMP\0" + (guard if image.plain(name) in image.GUARDED else b""))
        lines = [f"kernel/{name}.ko:" + (" kernel/mem_buf.ko kernel/gh_msgq.ko" if name == "msm_drm" else "") for name in names]
        add("modules.dep", "\n".join(lines).encode())
    return folder / "Image-Quest3", folder / "modules-Quest3.tar.gz"


class Quest3SBackup(unittest.TestCase):
    def test_the_image_has_its_storage_drivers_and_starts_only_on_a_3s(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = pathlib.Path(temp)
            kernel, _ = kernel_parts(folder)
            version, guard = "5.10.252-test", image.GUARD
            names = sorted(image.words("quest3s-modules.txt") | set(image.STORAGE))
            with tarfile.open(folder / "m.tar.gz", "w:gz") as archive:
                def add(name, data):
                    item = tarfile.TarInfo(f"lib/modules/{version}/{name}")
                    item.size = len(data)
                    archive.addfile(item, io.BytesIO(data))
                for name in names:
                    add(f"kernel/{name}.ko", b"vermagic=" + version.encode() + b" SMP\0" + (guard if image.plain(name) in image.GUARDED else b""))
                add("modules.dep", "\n".join(f"kernel/{name}.ko:" for name in names).encode())
            made, order = image.build(kernel, folder / "m.tar.gz", quest3s=True)
        self.assertFalse([name for name in order if "ufs" in name])
        for name in image.STORAGE:
            self.assertIn(f"{name}.ko".replace("_", "").encode(), made[44:1580] + self.listed(made).replace(b"_", b"").replace(b"-", b""))
        ask = {"product": "panther", "unlocked": "yes", "max-download-size": "0x30000000"}
        self.assertEqual(boot.refusals(made, ask.get), [])
        self.assertEqual(len(boot.refusals(made, {**ask, "product": "eureka"}.get)), 1)

    def listed(self, made):
        kernel, ramdisk = struct.unpack_from("<2I", made, 8)
        rest, files = made[4096 + -(-kernel // 4096) * 4096:][:ramdisk][4:], {}
        while rest:
            unzip = zlib.decompressobj(31)
            files.update({name: data for name, data, _ in image.port.cpio(unzip.decompress(rest))})
            rest = unzip.unused_data
        return files["lib/storage/order"]


class ImageTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)

    def contents(self, made):
        kernel, ramdisk = struct.unpack_from("<2I", made, 8)
        rest = made[4096 + -(-kernel // 4096) * 4096:][:ramdisk]
        self.assertEqual(rest[:4], b"\0" * 4)
        rest, files = rest[4:], {}
        while rest:
            unzip = zlib.decompressobj(31)
            files.update({name: data for name, data, _ in image.port.cpio(unzip.decompress(rest))})
            rest = unzip.unused_data
        return files

    def test_image(self):
        made, order = image.build(*kernel_parts(self.folder))
        self.assertEqual((struct.unpack_from("<I", made, 20)[0], struct.unpack_from("<I", made, 40)[0]), (1584, 4))
        files = self.contents(made)
        self.assertIn(b"quest3: ", files["init"])
        self.assertEqual(files["lib/modules/quest3.order"].decode().split(), order)
        self.assertEqual(order[-1], "msm_drm.ko")
        self.assertEqual((files["bin/picture"][:4], files["bin/picture"][18]), (b"\x7fELF", 183))
        self.assertLess(order.index("gh_msgq.ko"), order.index("msm_drm.ko"))
        self.assertTrue(all(f"lib/modules/{name}" in files for name in order))
        self.assertFalse([name for name in files if re.search("ufs|pdfu|spss|spcom|storage", name)])
        self.assertFalse([name for name in order if re.search("wlan|camera|syncboss|wdt", name)])
        self.assertEqual(boot.refusals(made, {"product": "eureka", "unlocked": "yes", "max-download-size": "0x30000000"}.get), [])

    def test_graphics(self):
        parts, firmware = self.folder, self.folder / "firmware"
        kernel, modules = kernel_parts(parts)
        self.assertEqual(image.graphics(firmware, parts / "q3sgputest.tar.gz"), [])
        firmware.mkdir()
        (firmware / "a740v3_sqe.fw").write_bytes(b"fw")
        self.assertEqual(image.graphics(firmware, parts / "q3sgputest.tar.gz"), [])
        with tarfile.open(parts / "q3sgputest.tar.gz", "w:gz") as archive:
            item = tarfile.TarInfo("./usr/bin/gpu")
            item.size, item.mode = 2, 0o755
            archive.addfile(item, io.BytesIO(b"#!"))
        made, order = image.build(kernel, modules, image.graphics(firmware, parts / "q3sgputest.tar.gz"))
        files = self.contents(made)
        self.assertEqual(files["lib/firmware/a740v3_sqe.fw"], b"fw")
        self.assertEqual(files["usr/bin/gpu"], b"#!")
        self.assertEqual(files["lib/modules/quest3.graphics"].decode().split(), ["gpucc_anorak.ko", "msm_kgsl.ko"])
        self.assertNotIn("msm_kgsl.ko", order)
        self.assertIn("lib/modules/msm_kgsl.ko", files)

    def test_the_programs_need_nothing_that_steamos_lacks(self):
        for name in ("driver_q2hmd.so", "libq2vrdisplay.so", "libq3sdirect.so", "tracking/libq2island.so", "tracking/q2islandhost", "tracking/q2metapose"):
            self.assertNotIn(b"__aarch64_", (image.HERE / "prebuilt" / name).read_bytes(), name)

    def test_desktop(self):
        firmware = self.folder / "firmware"
        firmware.mkdir()
        (firmware / "a740v3_sqe.fw").write_bytes(b"fw")
        (firmware / "qca6490").mkdir()
        (firmware / "qca6490" / "m3.bin").write_bytes(b"m3")
        mesa = self.folder / "q2gl-Quest3.tar.gz"
        with tarfile.open(mesa, "w:gz") as archive:
            for name in ("./lib/libGLX_mesa.so.0.0.0", "./lib/libvulkan_lvp.so", "./share/vulkan/icd.d/lvp_icd.aarch64.json", "./include/gbm.h"):
                item = tarfile.TarInfo(name)
                item.size = 2
                archive.addfile(item, io.BytesIO(b"so"))
            item = tarfile.TarInfo("./lib/libGLX_mesa.so.0")
            item.type, item.linkname = tarfile.SYMTYPE, "libGLX_mesa.so.0.0.0"
            archive.addfile(item)
        with mock.patch.object(image.check_module, "problems", return_value=([], 0, [])):
            made, order = image.build(*kernel_parts(self.folder), image.graphics(firmware), mesa)
        files = self.contents(made)
        packed = {name: place for place, name in enumerate(files)}
        early = [name for name, place in packed.items() for folder in pathlib.PurePosixPath(name).parents if packed.get(str(folder), 0) > place]
        self.assertEqual(early, [])
        self.assertTrue([name for name in files if re.fullmatch(r"usr/share/q3svr/ntsync-.+\.ko", name)])
        with tarfile.open(fileobj=io.BytesIO(files["usr/share/quest3gl.tar.gz"])) as archive:
            self.assertEqual([item.name for item in archive], ["./lib/libGLX_mesa.so.0.0.0", "./lib/libGLX_mesa.so.0"])
        self.assertFalse([name for name in files if re.search("ufs|pdfu|spss|spcom|storage|a650|q3slogo|q3scharge", name)])
        self.assertFalse([name for name, data in files.items() if b"\0" not in data and b"Quest 3S" in data])
        self.assertIn(b"\nhostname quest3\n", files["init.q3s"])
        self.assertIn(b"PANEL_W, PANEL_H, PANEL_PITCH, COLUMNS = (4128, 2208, 16512, 4) if Q3", files["init.q3s"])
        self.assertTrue(files["etc/q3s"].endswith((image.HERE / "steamos-root").read_bytes()))
        self.assertIn("lib/modules/msm_kgsl.ko", files)
        wifi = files["lib/modules/quest3.wifi"].decode().split()
        self.assertEqual({"qrtr.ko", "qrtr_mhi.ko", "btpower.ko", "wlan.ko"} - set(wifi), set())
        self.assertTrue(all(f"lib/modules/{name}" in files for name in wifi) and not set(wifi) & set(order))
        tracking = files["lib/modules/quest3.tracking"].decode().split()
        self.assertEqual({"camera.ko", "syncboss_spi.ko", "meta_swd.ko", "cdsp_loader.ko", "videocc_anorak.ko"} - set(tracking), set())
        self.assertLess(tracking.index("qrtr.ko"), min(tracking.index(name) for name in ("qcom_q6v5_pas.ko", "frpc_adsprpc.ko")))
        self.assertLess(tracking.index("videocc_anorak.ko"), tracking.index("msm_eva.ko"))
        self.assertTrue(all(f"lib/modules/{name}" in files for name in tracking) and not set(tracking) & set(order))
        sound = files["lib/modules/quest3.sound"].decode().split()
        self.assertEqual({"machine_dlkm.ko", "snd_soc_max98388.ko", "adsp_loader_dlkm.ko"} - {name.replace("-", "_") for name in sound}, set())
        self.assertTrue(all(f"lib/modules/{name}" in files for name in sound) and not set(sound) & set(order))
        video = files["lib/modules/quest3.video"].decode().split()
        self.assertEqual(video[-1], "msm_video.ko")
        self.assertTrue(all(f"lib/modules/{name}" in files for name in video) and not set(video) & {*order, *tracking})
        self.assertEqual(files["lib/firmware/qca6490/m3.bin"], b"m3")
        drivers = self.folder / "storage"
        drivers.mkdir()
        (drivers / "ufs_qcom.ko").write_bytes(b"\0vermagic=5.10.252-test SMP\0depends=phy-qcom-ufs,ufshcd-crypto-qti\0")
        (drivers / "ufshcd-crypto-qti.ko").write_bytes(b"\0vermagic=5.10.252-test SMP\0depends=\0")
        with mock.patch.object(image.check_module, "problems", return_value=([], 0, [])), mock.patch.object(image, "storage", wraps=image.storage) as storage:
            with mock.patch.object(pathlib.Path, "read_bytes", lambda path, real=pathlib.Path.read_bytes: b"\x7fELFput" if path.name == "q3put" else real(path)):
                own = image.build(*kernel_parts(self.folder), image.graphics(firmware), mesa, drivers)[0]
        inside = self.contents(own)
        self.assertEqual(set(inside) - set(files), {"etc/steamos-own", "lib/storage", "lib/storage/order", "usr/bin/q3put", *(f"lib/storage/{name}" for name in inside["lib/storage/order"].decode().split())})
        self.assertIn(b"q3s_rootdev=userdata q3s_storage=run", own[44:1580])
        self.assertNotIn(b"quest3_keep", own[44:1580])
        self.assertIn(b"q3s_rootdev=nbd0", made[44:1580])
        self.assertNotIn(b"q3s_storage", made[44:1580])
        self.assertEqual(boot.refusals(made, {"product": "eureka", "unlocked": "yes", "max-download-size": "0x30000000"}.get), [])

    def test_storage_driver_is_refused(self):
        with self.assertRaises(ValueError):
            image.build(*kernel_parts(self.folder, ["ufs_qcom"]))

    def test_backup(self):
        driver = self.folder / "storage"
        driver.mkdir()
        (driver / "ufs_qcom.ko").write_bytes(b"\0vermagic=5.10.252-test SMP\0depends=phy-qcom-ufs,ufshcd-crypto-qti\0")
        with mock.patch.object(image.check_module, "problems", return_value=([], 0, [])), self.assertRaisesRegex(ValueError, "needs ufshcd_crypto_qti|missing for the storage"):
            image.build(*kernel_parts(self.folder), keep=driver)
        (driver / "ufshcd-crypto-qti.ko").write_bytes(b"\0vermagic=5.10.252-test SMP\0depends=crypto-qti-common\0")
        program = self.folder / "prebuilt"
        program.mkdir()
        for name in ("picture", "q3keep"):
            (program / name).write_bytes(b"\x7fELF" + name.encode())
        real = image.HERE
        with mock.patch.object(image.check_module, "problems", return_value=([], 0, [])), mock.patch.object(image, "HERE", self.folder), mock.patch.object(image, "text", lambda name: (real / name).read_bytes()):
            made, order = image.build(*kernel_parts(self.folder), keep=driver)
        files = self.contents(made)
        storage = files["lib/storage/order"].decode().split()
        self.assertEqual(storage[-1], "ufs_qcom.ko")
        self.assertLess(storage.index("ufshcd_crypto_qti.ko"), storage.index("ufs_qcom.ko"))
        self.assertIn("phy_qcom_ufs_qmp_v4_anarok.ko", storage)
        self.assertTrue(all(f"lib/storage/{name}" in files for name in storage) and not set(storage) & set(order))
        self.assertIn(b"quest3_keep=1", made[44:1580])
        self.assertFalse([name for name in files if name.startswith("lib/modules/") and "ufs" in name])
        self.assertEqual(files["usr/bin/q3keep"], b"\x7fELFq3keep")
        self.assertEqual(boot.refusals(made, {"product": "eureka", "unlocked": "yes", "max-download-size": "0x30000000"}.get), [])
        with mock.patch.object(image.check_module, "problems", return_value=([], 0, [])), mock.patch.object(image, "HERE", self.folder), mock.patch.object(image, "text", lambda name: (real / name).read_bytes()):
            (program / "q3put").write_bytes(b"\x7fELFput")
            writer = self.contents(image.build(*kernel_parts(self.folder), keep=driver, put=True)[0])
        self.assertTrue("usr/bin/q3put" in writer and "usr/bin/q3keep" not in writer and "usr/bin/q3put" not in files)
        with mock.patch.object(image.check_module, "problems", return_value=(["another kernel"], 0, [])), self.assertRaisesRegex(ValueError, "does not fit"):
            image.build(*kernel_parts(self.folder), keep=driver)

    def test_a_driver_without_the_block_is_refused(self):
        with self.assertRaisesRegex(ValueError, "motion chip"):
            image.build(*kernel_parts(self.folder, guard=b""))

    def test_boot_refuses(self):
        good = {"product": "eureka", "unlocked": "yes", "max-download-size": "8192"}
        made = image.header(1, 1)
        self.assertEqual(boot.refusals(made, good.get), [])
        for name, wrong in (("product", "panther"), ("unlocked", "no"), ("max-download-size", "100")):
            self.assertEqual(len(boot.refusals(made, {**good, name: wrong}.get)), 1)
        self.assertEqual(len(boot.refusals(b"ANDROID!" + bytes(4088), good.get)), 1)
        for verb in ("flash", "erase", "set_active", "oem", "flashing", "format", "reboot"):
            with self.assertRaises(PermissionError):
                boot.fastboot("never", "x", verb)

    def test_report_without_serial_number(self):
        packed = io.BytesIO()
        with tarfile.open(fileobj=packed, mode="w:gz") as archive:
            data = b'androidboot.serialno = "HIDDEN12345"\nUSB1 and HIDDEN12345'
            item = tarfile.TarInfo("report/bootconfig.txt")
            item.size = len(data)
            archive.addfile(item, io.BytesIO(data))
        boot.unpack(packed.getvalue(), self.folder / "log", "OTHER123")
        self.assertNotIn(b"HIDDEN", (self.folder / "log" / "bootconfig.txt").read_bytes())

    def test_receive(self):
        whole = gzip.compress(random.Random(1).randbytes(300000))
        tries, asked, half_closed = [whole[:100000], b"", whole], [], []

        class Link:
            def __init__(self, *_):
                self.data = io.BytesIO(tries.pop(0))

            def __enter__(self):
                return self

            def __exit__(self, *_):
                self.data.close()

            def settimeout(self, _):
                pass

            def connect(self, where):
                asked.append(where)

            def shutdown(self, _):
                half_closed.append(True)

            def recv(self, size):
                return self.data.read(size)

        with mock.patch.object(boot.socket, "socket", Link), mock.patch.object(boot.socket, "if_nameindex", lambda: [(7, "usb")]), \
                mock.patch.object(boot.time, "sleep", lambda _: None):
            self.assertEqual(boot.receive(5), whole)
        self.assertEqual(asked, [("fe80::51:33ff:fe00:1", 10808, 0, 7)] * 3)
        self.assertFalse(half_closed)


if __name__ == "__main__":
    unittest.main()
