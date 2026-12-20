import os
import re
import gzip
import json
import time
import hashlib
import tarfile
import argparse
import subprocess
import urllib.request
from pathlib import Path


def latest_release(repo: str, gh_token: str | None = None):
    headers = {"Accept": "application/vnd.github+json"}
    if gh_token:
        headers["Authorization"] = f"Bearer {gh_token}"

    response = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/releases/latest", headers=headers
    )
    with urllib.request.urlopen(response) as json_resp:
        data: dict = json.load(json_resp)

    ver = data["tag_name"]
    return ver[1:], f"https://github.com/{repo}/releases/download/{ver}"


def remote_md5(url: str, md5_txt: str, tar_name: str):
    txt = urllib.request.urlopen(f"{url}/{md5_txt}").read().decode()
    return re.search(
        rf"^([a-f0-9]{{32}})\s+./{tar_name}\.tar\.gz$",
        txt,
        re.M,
    ).group(1)


def local_md5(fpath: str):
    h = hashlib.md5()
    with Path(fpath).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)

    return h.hexdigest()


def verify(dld_path: str, dld_md5: str):
    print("\n校验 MD5 ...")
    if local_md5(dld_path) != dld_md5:
        raise RuntimeError("MD5 校验失败，文件可能被篡改")

    print("MD5 校验通过")


def download(url: str, dld_to: str, dld_md5: str, tar_name: str):
    dld_file = Path(dld_to)
    if dld_file.exists() and local_md5(dld_file) == dld_md5:
        print("本地文件已存在且校验通过，跳过下载")
        return dld_to

    print("正在下载 ...")
    os.makedirs(os.path.dirname(dld_to), exist_ok=True)
    urllib.request.urlretrieve(
        f"{url}/{tar_name}.tar.gz",
        dld_file,
        reporthook=lambda b, bsize, tsize: print(
            f"\r{b * bsize / 1024 / 1024:.1f} MB / {tsize / 1024 / 1024:.1f} MB",
            end="",
            flush=True,
        ),
    )
    verify(dld_to, dld_md5)
    return dld_to


def extract(fpath: str, extracto: str):
    extract_dir = Path(extracto)
    extract_dir.mkdir(exist_ok=True)
    with tarfile.open(Path(fpath), "r:gz") as tar:
        tar.extractall(extract_dir)

    print(f"解压完成，文件位于 {extract_dir.absolute()}")


def rm_cr():
    if os.name == "nt":
        print("CRLF 转 LF")
        subprocess.run(
            [
                "bash",
                "-c",
                r"find './' -type f -name '*.sh' -exec sed -i 's/\r$//' {} \;",
            ],
            check=True,
        )


def pack(module_name: str):
    print("打包中...")
    output = f"{module_name}.tar.gz"
    root = Path(module_name)
    paths = sorted((root, *root.rglob("*")), key=lambda path: path.as_posix())
    with open(output, "wb") as output_file:
        with gzip.GzipFile(
            filename="", mode="wb", fileobj=output_file, mtime=0
        ) as gzip_file:
            with tarfile.open(
                fileobj=gzip_file, mode="w", format=tarfile.GNU_FORMAT
            ) as archive:
                for path in paths:
                    info = archive.gettarinfo(str(path), arcname=path.as_posix())
                    info.mtime = 0
                    info.uid = 0
                    info.gid = 0
                    info.uname = ""
                    info.gname = ""
                    if info.isfile():
                        with path.open("rb") as file:
                            archive.addfile(info, file)
                    else:
                        archive.addfile(info)

    print(f"打包完成, 输出 {output}")
    return f"./{output}"


def release(
    repo_name: str,
    md5_txt: str,
    tar_name: str,
    proj_name="openlist",
    delay=3,
    gh_token: str | None = None,
):
    try:
        ver, url = latest_release(repo_name, gh_token)
        md5 = remote_md5(url, md5_txt, tar_name)
        tar = download(url, f"./__pycache__/{md5}.tar.gz", md5, tar_name)
        extract(tar, f"./{proj_name}/bin")
        with open(f"./{proj_name}/version", "w", encoding="utf-8") as f:
            f.write(ver)

        rm_cr()
        pack(proj_name)

    except Exception as e:
        print(f"发布出错: {e}, {delay}s 后重试中...")
        time.sleep(delay)
        release(repo_name, md5_txt, tar_name, proj_name, delay, gh_token)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build the OpenList plugin package")
    parser.add_argument(
        "--gh-token",
        "--gh_token",
        dest="gh_token",
        default=None,
        help="Optional GitHub token for authenticated API requests",
    )
    args = parser.parse_args()
    release(
        repo_name="OpenListTeam/OpenList",
        md5_txt="md5-linux-musl.txt",
        tar_name="openlist-linux-musl-arm64",
        gh_token=args.gh_token,
    )
