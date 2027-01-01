#!/bin/sh
set -e
cd "$(dirname "$0")"
out=$(mktemp -d)
${CC:-clang} -g -fsanitize=undefined -Wall -DFAKE -o "$out/check" decoder.c decoder_check.c decoder_fake.c -lpthread
${CC:-clang} -g -fsanitize=address,undefined -Wall -o "$out/hand" decoder_hand_check.c
"$out/hand"
${CC:-clang} -g -fsanitize=address,undefined -Wall -o "$out/turn" decoder_ten_check.c -lpthread
"$out/turn"
${CC:-clang} -g -fsanitize=address,undefined -Wall -o "$out/steady" decoder_steady_check.c
"$out/steady"
python3 - "$out" <<'P'
import sys
for name, wide, high, head in (("big", 3840, 2160, b""), ("small", 1280, 736, b""), ("ten", 1280, 736, b"\0\0\0\1\x42\1\1\x02\x20\xff\xff\xff")):
    with open(f"{sys.argv[1]}/{name}", "wb") as file:
        for n in range(40):
            file.write((b"" if n else head) + b"\0\0\0\1" + bytes([0x02, 1, 0x80, wide // 16, (high + 15) // 16, n]) + b"\x55" * (300 + n))
            file.write(b"\0\0\0\1" + bytes([0x02, 1, 0x40]) + b"\x66" * 50)
P
for form in packed plain; do
  "$out/check" hevc $form "$out/big" 3840 2160 "$out/small" 1280 736 "$out/big" 3840 2160
done
for form in ten p010; do "$out/check" hevc $form "$out/ten" 1280 736; done
rm -r "$out"
echo "the streaming client's calls reach the video chip"
