"""Install the local CTranslate2 model. No course files are accessed."""

import hashlib
import subprocess

from engine import MODEL

FILES = {
    "config.json": "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828",
    "vocabulary.txt": "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913",
    "tokenizer.json": "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab",
    "model.bin": "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
}


def valid(path, expected):
    if not path.is_file():
        return False
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == expected


def install():
    MODEL.mkdir(parents=True, exist_ok=True)
    for name, sha in FILES.items():
        dest = MODEL / name
        if valid(dest, sha):
            print("OK", name)
            continue
        if dest.exists():
            raise RuntimeError(f"檔案校驗不符，請先移開 {dest} 再重試。")
        part = dest.with_suffix(dest.suffix + ".part")
        url = f"https://huggingface.co/Systran/faster-whisper-small/resolve/main/{name}"
        subprocess.run(
            [
                "curl.exe",
                "--proto",
                "=https",
                "--retry",
                "2",
                "-fL",
                url,
                "-o",
                str(part),
            ],
            check=True,
        )
        if not valid(part, sha):
            raise RuntimeError(f"{name} SHA-256 校驗失敗，請確認來源版本。")
        part.rename(dest)
        print("Installed", name)


if __name__ == "__main__":
    install()
