#!/usr/bin/env python3
import os
import re
import time

from rich.progress import track

import fuz_pb2
import json
import argparse
import getpass
import shutil
import logging
import zipfile
from urllib.request import Request, ProxyHandler, build_opener
from google.protobuf import json_format
from threading import Thread
from queue import Queue
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from rich import print
from rich.console import Console

console = Console()

COOKIE = "is_logged_in=true; fuz_session_key="
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)" \
             " AppleWebKit/537.36 (KHTML, like Gecko)" \
             " Chrome/96.0.4664.55" \
             " Safari/537.36" \
             " Edg/96.0.1054.34"

API_HOST = "https://api.comic-fuz.com"
IMG_HOST = "https://img.comic-fuz.com"
TABLE = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_"
T_MAP = {s: i for i, s in enumerate(TABLE)}

# 官方已下线 v1/magazine_viewer_2、v1/book_viewer_2、v1/manga_viewer，
# 旧路径现在只会回 nginx 的 404 "Resource not found"（与 ID 是否正确无关）。
BOOK_VIEWER_PATH = "/v1/book_viewer_3"
MAGAZINE_VIEWER_PATH = "/v1/magazine_viewer_3"
MANGA_VIEWER_PATH = "/v1/manga_viewer_2"

# 取图令牌：查看器接口的响应头会下发 fuz_image_token（Domain=comic-fuz.com，3 天有效）。
# img.comic-fuz.com 上的加密页（*.jpeg.enc）必须带上它，否则一律 403。
IMAGE_TOKEN = ""

# 登录 token 统一存放在 token.txt（纯文本，一行 fuz_session_key），已在 .gitignore 中。
TOKEN_FILE = "token.txt"

urlopen = build_opener()


def main():
    global urlopen
    parser = get_parser()
    args = parser.parse_args()
    # 添加代理
    if args.proxy:
        proxy_handler = ProxyHandler(
            {'http': f'http://{args.proxy}', 'https': f'http://{args.proxy}'})
        urlopen = build_opener(proxy_handler)
    else:
        urlopen = build_opener()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO, format="%(message)s")
    print(
        "[white]= [#f9487d]ComicFuz-Extractor [#00BFFF]made with [red]:red_heart-emoji: [#00BFFF]by EnkanRec Repaired "
        "[white]and [#00BFFF]Modified and repair by misaka10843[white]=")
    os.makedirs(args.output_dir, exist_ok=True)

    token = get_session(args.token_file, args.user_email, args.password)
    que = Queue(args.n_jobs)
    Thread(target=worker, args=(que,), daemon=True).start()
    downloaded = []
    for kind, handler in (("book", down_book), ("magazine", down_magazine), ("manga", down_manga)):
        target = getattr(args, kind)
        if not target:
            continue
        for index, item in enumerate(target.split(',')):
            if index:
                print(f"[bold green]正在等待10s后继续下载")
                time.sleep(10)
            downloaded.append(handler(args.output_dir, int(item), token, que))
    if args.compression:
        # 批量下载时每个目录都打包，去重但保持顺序
        for name in dict.fromkeys(downloaded):
            compression(args.compression, name, args.output_dir,
                        args.quality, args.keepog, clean=not args.no_clean)
    logging.debug("Done.")


def remember_image_token(headers):
    """从响应头的 Set-Cookie 中取出 fuz_image_token，供下载加密页时使用。"""
    global IMAGE_TOKEN
    for name, value in headers.items():
        if name.lower() != "set-cookie":
            continue
        m = re.search(r"fuz_image_token=([0-9a-fA-F]+)", value)
        if m:
            IMAGE_TOKEN = m.group(1)


def image_headers() -> dict:
    headers = {"user-agent": USER_AGENT}
    if IMAGE_TOKEN:
        headers["cookie"] = f"fuz_image_token={IMAGE_TOKEN}"
    return headers


def sign(email: str, password: str) -> str:
    body = fuz_pb2.SignInRequest()
    body.deviceInfo.deviceType = fuz_pb2.DeviceInfo.DeviceType.BROWSER
    body.email = email
    body.password = password
    url = API_HOST + "/v1/sign_in"
    req = Request(url, body.SerializeToString(), method="POST")
    try:
        with urlopen.open(req) as r:
            res = fuz_pb2.SignInResponse()
            res.ParseFromString(r.read())
            if not res.success:
                logging.error("Login failed")
                exit(1)
            remember_image_token(r.headers)
            for header in r.headers:
                m = re.match(r'fuz_session_key=(\w+)(;.*)?', r.headers[header])
                if m:
                    return m.group(1)
    except Exception as e:
        console.print_exception(show_locals=True)
        exit()


def check_sign(token: str) -> bool:
    url = API_HOST + "/v1/web_mypage"
    headers = {
        "user-agent": USER_AGENT,
        "cookie": COOKIE + token
    }
    req = Request(url, headers=headers, method="POST")
    try:
        with urlopen.open(req) as r:
            remember_image_token(r.headers)
            res = fuz_pb2.WebMypageResponse()
            res.ParseFromString(r.read())
            if res.mailAddress:
                print(f"[#FFB6C1]Login as: {res.mailAddress}")
                return True
            return False
    except Exception as e:
        console.print_exception(show_locals=True)
        exit()


def looks_like_token(value: str) -> bool:
    """判断 `-t` 收到的是不是 token 本身，而不是一个文件路径。

    token 是几十位的十六进制串（形如 fuz_session_key 的值）。用户常常直接把 token
    粘给 `-t`，这时绝不能用它当文件名去建文件，否则就会多出一个以 token 命名的垃圾文件。
    """
    value = str(value).strip()
    if not value or re.search(r"[\\/]", value):
        return False
    if re.fullmatch(r"[0-9a-fA-F]{32,}", value):
        return True
    # 兜底：没有扩展名、够长、不含空白的怪串，也按 token 处理
    return "." not in value and len(value) >= 32 and not re.search(r"\s", value)


def save_token(path: str, token: str) -> bool:
    """把 token 以纯文本一行写进文件（默认 token.txt）。"""
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(token.strip() + "\n")
        print(f"[bold green]您的token已经存放到{path}中，请妥善保管")
        return True
    except OSError as e:
        console.print_exception(show_locals=True)
        console.print(f"\n[bold yellow]token 保存到 {path} 失败：{e}\n"
                      "本次仍可继续下载，但下次需要重新登录")
        return False


def get_session(file: str, user: str, pwd: str) -> str:
    """读取/生成 token，统一以纯文本存进 token.txt。

    - `-t ""`（空字符串）：游客身份，不读也不写任何文件；
    - `-t <token>`：粘进来的是 token 本身，直接用它，并顺手写进 token.txt；
    - 文件里已有 token 且校验通过：直接用；
    - 文件不存在或内容为空：索取邮箱与密码，登录成功后把 token 写回该文件。
    """
    if not file:
        logging.info("未指定 token 文件，以游客身份下载（仅免费部分）")
        return ""
    inline = ""
    if looks_like_token(file):
        inline = str(file).strip()
        print(f"[bold yellow]-t 收到的是 token 本身（{inline[:8]}…），"
              f"将存进 {TOKEN_FILE}，不再单独建文件")
        file = TOKEN_FILE
    path = os.path.abspath(file)
    if inline:
        if check_sign(inline):
            save_token(path, inline)
            return inline
        print("[bold yellow]这个 token 已失效，需要重新登录")
    elif os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            token = f.read().strip()
        if token:
            if check_sign(token):
                return token
            print(f"[bold yellow]{file} 里的 token 已失效，需要重新登录")
        else:
            logging.debug("Token 文件 %s 是空的，需要登录", file)
    if not user:
        user = prompt_line("您的邮箱: ")
        if not user:
            print("[bold yellow]没有输入邮箱，以游客身份下载（仅免费部分）")
            return ""
    if not pwd:
        pwd = prompt_line("您的密码: ", secret=True)
    if not pwd:
        print("[bold yellow]没有输入密码，以游客身份下载（仅免费部分）")
        return ""
    token = sign(user, pwd)
    if not token:
        console.print("\n[bold red]登录接口没有返回 token，无法保存")
        exit(1)
    save_token(path, token)
    return token.strip()


def prompt_line(label: str, secret: bool = False) -> str:
    """读一行输入；管道/非交互环境下拿不到输入就返回空串，不抛异常。"""
    try:
        return (getpass.getpass(label) if secret else input(label)).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return ""


def b64_to_10(s: str) -> int:
    i = 0
    for c in s:
        i = i * 64 + T_MAP[c]
    return i


def get_index(path: str, body: str, token: str) -> str:
    url = API_HOST + path
    headers = {"user-agent": USER_AGENT}
    if token:
        headers["cookie"] = COOKIE + token
    req = Request(url, body, headers, method="POST")
    try:
        with urlopen.open(req) as r:
            remember_image_token(r.headers)
            return r.read()
    except Exception as e:
        console.print_exception(show_locals=True)
        console.print("\n[bold red]获取相关信息出错！\n请检查ID参数是否正确！\n或者稍后重试")
        exit()


def get_book_index(book_id: int, token: str) -> fuz_pb2.BookViewer2Response:
    body = fuz_pb2.BookViewer2Request()
    body.deviceInfo.deviceType = fuz_pb2.DeviceInfo.DeviceType.BROWSER
    body.bookIssueId = book_id
    body.viewerMode.imageQuality = fuz_pb2.ViewerMode.ImageQuality.HIGH

    res = get_index(BOOK_VIEWER_PATH, body.SerializeToString(), token)
    index = fuz_pb2.BookViewer2Response()
    index.ParseFromString(res)
    return index


def get_magazine_index(magazine_id: int, token: str) -> fuz_pb2.MagazineViewer2Response:
    body = fuz_pb2.MagazineViewer2Request()
    body.deviceInfo.deviceType = fuz_pb2.DeviceInfo.DeviceType.BROWSER
    body.magazineIssueId = magazine_id
    body.viewerMode.imageQuality = fuz_pb2.ViewerMode.ImageQuality.HIGH

    res = get_index(MAGAZINE_VIEWER_PATH, body.SerializeToString(), token)
    index = fuz_pb2.MagazineViewer2Response()
    index.ParseFromString(res)
    return index


def get_manga_index(manga_id: int, token: str) -> fuz_pb2.MangaViewerResponse:
    body = fuz_pb2.MangaViewerRequest()
    body.deviceInfo.deviceType = fuz_pb2.DeviceInfo.DeviceType.BROWSER
    body.chapterId = manga_id
    body.viewerMode.imageQuality = fuz_pb2.ViewerMode.ImageQuality.HIGH

    res = get_index(MANGA_VIEWER_PATH, body.SerializeToString(), token)
    index = fuz_pb2.MangaViewerResponse()
    index.ParseFromString(res)
    return index


def download_thumb(save_dir: str, url: str, overwrite=False):
    name = re.match(r'.*/([0-9a-zA-Z_-]+)\.(\w+)\?.*', url)
    if not name or not name.group(1):
        print("Can't gass filename: ", url)
        return
    name = f"{save_dir}{b64_to_10(name.group(1))}.{name.group(2)}"
    if not overwrite and os.path.exists(name):
        return
    with open(name, "wb") as f:
        with urlopen.open(Request(IMG_HOST + url, headers=image_headers())) as r:
            f.write(r.read())
    # os.system(f"curl -s \"{IMG_HOST}{url}\" -o {name}")


def download(save_dir: str, image: fuz_pb2.ViewerPage.Image, overwrite=False):
    if not image.imageUrl:
        logging.debug("Not an image: %s", image)
        return
    name = re.match(r'.*/([0-9a-zA-Z_-]+)\.(\w+)\.enc\?.*', image.imageUrl)
    if not name or not name.group(1):
        logging.debug("Can't gass filename: %s", image)
        return
    name_num = "%03d" % b64_to_10(name.group(1))
    name = f"{save_dir}{name_num}.{name.group(2)}"
    if not overwrite and os.path.exists(name):
        logging.debug("Exists, continue: %s", name)
        return
    try:
        with urlopen.open(Request(IMG_HOST + image.imageUrl, headers=image_headers())) as r:
            data = r.read()
    except Exception as e:
        time.sleep(5)
        with urlopen.open(Request(IMG_HOST + image.imageUrl, headers=image_headers())) as r:
            data = r.read()
    key = bytes.fromhex(image.encryptionKey)
    iv = bytes.fromhex(image.iv)
    decryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
    out = decryptor.update(data) + decryptor.finalize()
    with open(name, "wb") as f:
        f.write(out)
    # os.system(f"curl -s \"{IMG_HOST}{image.imageUrl}\" | openssl aes-256-cbc -d -K {image.encryptionKey} -iv {
    # image.iv} -in - -out {name}")
    logging.debug("Downloaded: %s", name)


def down_pages(
        save_dir: str,
        data,  # : fuz_pb2.BookViewer2Response | fuz_pb2.MagazineViewer2Response | fuz_pb2.MangaViewerResponse,
        que: Queue,
        book_name: str
):
    os.makedirs(save_dir, exist_ok=True)
    with open(save_dir + "index.protobuf", "wb") as f:
        f.write(data.SerializeToString())
    with open(save_dir + "index.json", "w", encoding='utf-8') as f:
        json.dump(json_format.MessageToDict(data),
                  f, ensure_ascii=False, indent=4)

    # downloadThumb(save_dir, data.bookIssue.thumbnailUrl)

    for page in track(data.pages, description=f"[bold yellow]正在下载:{book_name}[/]"):
        t = Thread(target=download, name=page.image.imageUrl,
                   args=(save_dir, page.image))
        t.start()
        # download(save_dir, page)
        que.put(t)
    que.join()


def down_book(out_dir: str, book_id: int, token: str, que: Queue):
    book = get_book_index(book_id, token)
    book_issue_id = str(book.bookIssue.bookIssueId)
    # 单行本沿用官方原名：卷号保持半角数字，不做全角转换（如 ぬるめた　6巻）
    name = safe_dir_name(book.bookIssue.bookIssueName, f"b{book_id}")
    down_pages(
        f"{out_dir}/{name}/", book, que,
        f"[{book_issue_id}]{book.bookIssue.bookIssueName}")
    print(
        f"[bold green]{name}下载完成！如果下载时遇见报错，请重新运行一下命令即可")
    return name


def down_magazine(out_dir: str, magazine_id: int, token: str, que: Queue):
    magazine = get_magazine_index(magazine_id, token)
    magazine_name = str(magazine.magazineIssue.magazineName)
    if magazine_name == 'まんがタイムきらら':
        magazine_name = "Kirara"
    elif magazine_name == 'まんがタイムきららMAX':
        magazine_name = "Max"
    elif magazine_name == 'まんがタイムきららキャラット':
        magazine_name = "Carat"
    elif magazine_name == 'まんがタイムきららフォワード':
        magazine_name = "Forward"
    # 杂志月号统一成「杂志名 + 半角空格 + 全角数字月号」：
    #   Kirara ２０２７年１月号 / Max ２０２６年１２月号
    name = f"{magazine_name} " \
           f"{safe_dir_name(to_wide_digits(magazine.magazineIssue.magazineIssueName), f'z{magazine_id}')}"
    down_pages(
        f"{out_dir}/{name}/", magazine, que,
        f"[{magazine_name}]{magazine.magazineIssue.magazineIssueName}[/]")
    print(
        f"[bold green]{name}下载完成！如果下载时遇见报错，请重新运行一下命令即可")
    return name


def manga_work_name(manga: fuz_pb2.MangaViewerResponse) -> str:
    """从分享文案 sns.body 里抠出作品名。

    查看器接口不直接给作品名，但分享文案里有：
        「ゆうやけトリップ 第14話前編」を COMIC FUZ で今すぐ読もう！ #COMICFUZ
    去掉末尾的章节标题（viewerTitle）就是作品名。拿不到就返回空串。
    """
    m = re.search(r"「(.+?)」", str(manga.sns.body))
    if not m:
        return ""
    full = m.group(1).strip()
    title = str(manga.viewerTitle).strip()
    if title and full.endswith(title):
        full = full[:-len(title)].strip()
    return "" if full == title else full


def down_manga(out_dir: str, manga_id: int, token: str, que: Queue):
    manga = get_manga_index(manga_id, token)
    # 目录名统一成「作品名」章节标题（如「ゆうやけトリップ」第14話前編），
    # 这样单话一眼能看出属于哪部作品；作品名拿不到就只用章节标题。
    title = safe_dir_name(manga.viewerTitle, f"m{manga_id}")
    work = safe_dir_name(manga_work_name(manga))
    name = f"「{work}」{title}" if work else title
    down_pages(f"{out_dir}/{name}/", manga, que, f"[{manga_id}]{manga.viewerTitle}[/]")
    print(f"[bold green]{name}下载完成！如果下载时遇见报错，请重新运行一下命令即可")
    return name


ILLEGAL_NAME_CHARS = re.compile(r'[\\/:*?"<>|\r\n\t]+')


def safe_dir_name(name: str, fallback: str = "") -> str:
    """把标题/原名收拾成可用的目录名。

    只处理文件系统不允许的东西（\\ / : * ? " < > | 与控制字符，以及 Windows
    不允许的首尾空格和结尾的点），其余字符原样保留：
        第14話前編 -> 第14話前編
        1/2の彼女  -> 1_2の彼女
    """
    cleaned = ILLEGAL_NAME_CHARS.sub("_", str(name)).strip().rstrip(".")
    return cleaned or fallback


def to_wide_digits(text: str) -> str:
    """把半角的 0-9 换成全角 ０-９

    只用于杂志月号命名（单行本卷号保持官方原名、半角数字）：
        2025年5月号 -> ２０２５年５月号
        ２０２６年１２月号 -> ２０２６年１２月号
    """
    return "".join(
        chr(ord(ch) - ord("0") + ord("０")) if "0" <= ch <= "9" else ch
        for ch in str(text))


def pack_zip(archive_path: str, source_path: str, compresslevel: int = 6) -> str:
    """把目录打包成标准 zip（DEFLATE），结构与资源管理器/7-Zip 打出来的一致。

    条目顺序沿用「图片在前、index.* 在后」：
        Kirara ２０２７年１月号/
        Kirara ２０２７年１月号/000.jpeg
        ...
        Kirara ２０２７年１月号/index.json
    """
    arcname = os.path.basename(os.path.normpath(source_path))
    with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED,
                         compresslevel=compresslevel) as zf:
        zf.write(source_path, arcname + "/")
        for root, dirs, files in os.walk(source_path):
            dirs.sort()
            rel_root = os.path.relpath(root, source_path)
            prefix = arcname if rel_root == "." else \
                f"{arcname}/{rel_root.replace(os.sep, '/')}"
            for name in sorted(files, key=lambda n: (n.startswith("index"), n)):
                zf.write(os.path.join(root, name), f"{prefix}/{name}")
    return arcname


def remove_packed(source_path: str, archive_path: str) -> bool:
    """确认 zip 里每个文件都在、且大小一致后，才删除图片目录。

    宁可留着目录，也不冒「包没打全却把原图删了」的风险。
    """
    arcname = os.path.basename(os.path.normpath(source_path))
    try:
        with zipfile.ZipFile(archive_path) as zf:
            packed = {i.filename: i.file_size
                      for i in zf.infolist() if not i.filename.endswith("/")}
    except (zipfile.BadZipFile, OSError) as exc:
        print(f"[bold red]压缩包校验失败，保留图片目录：{exc}")
        return False
    missing = []
    for root, _dirs, files in os.walk(source_path):
        rel_root = os.path.relpath(root, source_path)
        for name in files:
            key = f"{arcname}/{name}" if rel_root == "." else \
                f"{arcname}/{rel_root.replace(os.sep, '/')}/{name}"
            if packed.get(key) != os.path.getsize(os.path.join(root, name)):
                missing.append(key)
    if missing:
        print(f"[bold red]压缩包缺少 {len(missing)} 个条目，保留图片目录：{source_path}")
        return False
    shutil.rmtree(source_path)
    print(f"[bold green]已删除图片目录：{source_path}")
    return True


def compression(com_type: int, download_dir: str, out_dir: str, im_quality: int,
                save_og: int, clean: bool = True):
    if not download_dir:
        print("[bold yellow]没有需要压缩的内容，跳过压缩")
        return
    source_path = os.path.abspath(os.path.join(out_dir, download_dir))
    if not os.path.isdir(source_path):
        print(f"[bold red]下载目录不存在，跳过压缩：{source_path}")
        return
    print("[bold yellow]正在进行压缩中...")
    all_run = com_type == 3
    og_path = os.path.abspath(os.path.join(out_dir, f"{download_dir}_og"))
    if (com_type == 2 or all_run) and save_og in (1, 2):
        if os.path.exists(og_path):
            shutil.rmtree(og_path)
        shutil.copytree(source_path, og_path)
        print(f'[bold green]已经将所有原文件复制到{og_path}中，准备开始图片压缩')
    if com_type == 2 or all_run:
        try:
            from PIL import Image
        except ImportError:
            print("[bold red]缺少 Pillow，跳过图片压缩（python -m pip install pillow）")
        else:
            with console.status(f"[bold yellow]正在将{download_dir}中的图片压缩"):
                for i in os.listdir(source_path):
                    # comic fuz 的图片后缀是 .jpeg
                    if os.path.splitext(i)[1] != '.jpeg':
                        continue
                    im_name = i.split('.')[0]
                    with Image.open(os.path.join(source_path, i)) as im:
                        im.save(os.path.join(source_path, f"{im_name}.jpg"),
                                quality=im_quality)
                    os.remove(os.path.join(source_path, i))
            print("[bold green]已经将所有图片压缩完毕")

    if com_type == 1 or all_run:
        archive = os.path.join(out_dir, f"{download_dir}.zip")
        with console.status(f"[bold yellow]正在将{download_dir}打包成zip中"):
            pack_zip(archive, source_path)
        print(f"[bold green]已经将图片打包压缩到{archive}")
        if clean:
            remove_packed(source_path, archive)
    if save_og == 2 and os.path.isdir(og_path):
        og_archive = os.path.join(out_dir, f"{download_dir}_og.zip")
        with console.status(f"[bold yellow]正在将{download_dir}的原图打包成zip中"):
            pack_zip(og_archive, og_path)
        print(f"[bold green]已经将原图打包压缩到{og_archive}")
        if clean:
            remove_packed(og_path, og_archive)


def get_parser():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        '-t',
        '--token-file',
        metavar='<Token文件路径>',
        default=TOKEN_FILE,
        help=f"Token文件路径（默认 {TOKEN_FILE}：存在且有效就直接用，不存在或为空会索取邮箱密码"
             f"并把 token 写回该文件；直接粘 token 值也认，会存进 {TOKEN_FILE}；"
             f"传 -t \"\" 则以游客身份下载、不读也不写）")
    parser.add_argument(
        '-u',
        '--user-email',
        metavar='<用户email>',
        help="用户email，不填且无Token的话会以游客身份登录")
    parser.add_argument(
        '-p',
        '--password',
        metavar='<密码>',
        nargs='?',
        help="密码可直接由命令行参数传入；不传入的话，如果指定了用户名（`-u`），将会询问")
    parser.add_argument(
        '-o',
        '--output-dir',
        metavar='<输出路径>',
        default=".",
        help="输出目录（默认当前目录）")
    parser.add_argument(
        '-j',
        '--n-jobs',
        metavar='<并行线程数>',
        type=int,
        default=16,
        help="并行线程数（默认16）")
    parser.add_argument(
        '-b',
        '--book',
        metavar='<BookId>',
        type=str,
        help="目标单行本Id")
    parser.add_argument(
        '-m',
        '--manga',
        metavar='<章节Id>',
        type=str,
        help="目标漫画章节Id（形如 comic-fuz.com/manga/<作品Id>/<章节Id> 里的后者；"
             "填作品Id会 404，因为那是作品而不是章节）")
    parser.add_argument(
        '-z',
        '--magazine',
        metavar='<MagazineId>',
        type=str,
        help="目标杂志Id")
    parser.add_argument(
        '-v',
        '--verbose',
        action="store_true",
        help="打印调试输出")
    parser.add_argument(
        '-y',
        '--proxy',
        metavar='<ip:port>',
        type=str,
        help="设置程序代理(http代理)")
    parser.add_argument(
        '-c',
        '--compression',
        metavar='<0/1/2/3>',
        type=int,
        default=1,
        choices=(0, 1, 2, 3),
        help="压缩方式：0为不压缩(保留图片目录)，1为仅打包zip(默认，打包校验通过后删除图片目录)，"
             "2为仅用PIL压缩图片，3为两者都做")
    parser.add_argument(
        '-n',
        '--no-clean',
        action="store_true",
        help="打包完成后不删除图片目录（默认打包成功并校验通过后删除）")
    parser.add_argument(
        '-k',
        '--keepog',
        metavar='<0/1/2>',
        default=0,
        type=int,
        help="是否保留原图片(默认不保留，1为保留，2为保留并压缩，0为不保留)")
    parser.add_argument(
        '-q',
        '--quality',
        metavar='<quality number>',
        type=int,
        default=80,
        help="设置压缩图片的质量(越高文件越大,默认80)")
    return parser


def worker(que: Queue):
    count = 0
    while True:
        item = que.get()
        count += 1
        item.join()
        # logging.debug("[%d] ok.", count)
        que.task_done()


main()
