![qwq](./repository-open-graph-template.png)

> [!WARNING]
> 此仓库在近期不会进行维护，如果您是希望下载杂志类，请使用 [Mini Ver](https://github.com/misaka10843/ComicFuz-MiniDownloader) 
> 
> 如果是希望下载非杂志类，请使用actions或源码进行下载

## 简介

使用python来下载Comic-fuz中的漫画单章节/单行本/杂志！

### 一些运行截图

![image.png](https://s2.loli.net/2023/12/22/vXOB2oZRiSt5Yms.png)
![image.png](https://s2.loli.net/2023/02/19/PdabVKxiqu3j2Az.png)
![image.png](https://s2.loli.net/2023/03/19/3salmTkZ4GEvgBV.png)

## 支持功能

* 漫画单章节/单行本/杂志多线程下载
* 使用代理
* 自定义线程数量
* 自定义下载文件夹
* 支持登录
* 支持自动压缩图片(可自定义压缩率)/生成压缩包
* 下载出错时等待5s后自动重试
* **批量下载(详细请见命令示例)**

如需其他功能可以在Issue中提出！

## 更多版本

* [Mini Ver](https://github.com/misaka10843/ComicFuz-MiniDownloader) ：精简版，仅支持杂志下载，支持调用/检测杂志更新
* [OneBot Ver](https://github.com/HoubunSOP/ComicFuz-MagazineDownloader) ：Mini Ver + OneBot的特殊版本，支持检测更新下载压缩并上传到qq群中


## Dependence

```bash
cryptography
protobuf
retrying
rich
pillow
```

依赖为 `protobuf`、`cryptography`、`rich`、`pillow`；打包使用标准库 `zipfile`，**不再需要 py7zr**。

## 如何使用

```bash
$ python main.py --help                                                       
usage: main.py [-h] [-t <Token文件路径>] [-u <用户email>] [-p [<密码>]] [-o <输出路径>] [-j <并行线程数>] [-b <BookId>] [-m <章节Id>] [-z <MagazineId>] [-v] [-y <ip:port>] [-c <0/1/2/3>] [-n] [-k <0/1/2>] [-q <quality number>]

options:
  -h, --help            show this help message and exit
  -t <Token文件路径>, --token-file <Token文件路径>
                        Token文件路径（默认 token.txt：存在且有效就直接用，不存在或为空会索取邮箱
                        密码并把 token 写回该文件；直接粘 token 值也认，会存进 token.txt；
                        传 -t "" 则以游客身份下载、不读也不写）
  -u <用户email>, --user-email <用户email>
                        用户email，不填且无Token的话会以游客身份登录
  -p [<密码>], --password [<密码>]
                        密码可直接由命令行参数传入；不传入的话，如果指定了用户名（`-u`），将会询问
  -o <输出路径>, --output-dir <输出路径>
                        输出目录（默认当前目录）
  -j <并行线程数>, --n-jobs <并行线程数>
                        并行线程数（默认16）
  -b <BookId>, --book <BookId>
                        目标单行本Id
  -m <章节Id>, --manga <章节Id>
                        目标漫画章节Id（形如 comic-fuz.com/manga/<作品Id>/<章节Id> 里的后者）
  -z <MagazineId>, --magazine <MagazineId>
                        目标杂志Id
  -v, --verbose         打印调试输出
  -y <ip:port>, --proxy <ip:port>
                        设置程序代理(http代理)
  -c <0/1/2/3>, --compression <0/1/2/3>
                        压缩方式：0为不压缩(保留图片目录)，1为仅打包zip(默认，打包校验通过后删除图片
                        目录)，2为仅用PIL压缩图片，3为两者都做
  -n, --no-clean        打包完成后不删除图片目录（默认打包成功并校验通过后删除）
  -k <0/1/2>, --keepog <0/1/2>
                        是否保留原图片(默认不保留，1为保留，2为保留并压缩，0为不保留)
  -q <quality number>, --quality <quality number>
                        设置压缩图片的质量(越高文件越大,默认80)


```

### 命名与打包（默认行为）

* **默认就会打包成 zip**（`-c 1`），不需要额外加参数：
  `python main.py -t token.txt -z 28355` → `Kirara ２０２７年１月号.zip`；
* 打包完成后会**逐个比对 zip 内条目名与文件大小**，校验通过才删除解压前的图片目录
  （校验不通过就保留目录并报警，绝不“包没打全却把原图删了”）；
* 想保留图片目录加 `-n`/`--no-clean`，想彻底不打包加 `-c 0`；
* 杂志目录名 = **杂志名 + 半角空格 + 全角数字月号**：`Kirara ２０２５年５月号`、`Max ２０２６年１２月号`；
  单行本沿用官方原名、**卷号保持半角数字**：`ぬるめた　6巻`；
  漫画单章节 = **`「作品名」章节标题`**：`-m 72975` → `「ゆうやけトリップ」第14話前編`
  （章节标题取自查看器 `viewerTitle`，作品名从返回里的分享文案 `sns.body`
  「『作品名 章节标题』を COMIC FUZ で今すぐ読もう！」中剥出来；两者任一缺失就退化，
  最差情况用 `m<章节Id>`）；
  三类名字只会替换文件名不允许的字符（`\ / : * ? " < > |`），其余原样保留。
* 页文件按页序号命名（`000.jpeg`、`001.jpeg`…）：加密页（`*.jpeg.enc`）取回后用 AES-CBC 解密。

### 命令示例

`fuz_down -t token.txt -m 2443 -y 127.0.0.1`

`python .\main.py -t token.txt -y 127.0.0.1:7890 -j 64 -z 26235`

`python main.py -t token.txt -y 127.0.0.1:7890 -j 64 -b 26001 -c 3 -q 60 -k 2`

`python .\main.py -t token.txt -y 127.0.0.1:7890 -j 64 -z 26235,26674,26793`

#### 如何批量下载

现在暂且只支持某个类型的批量下载，如漫画单章节/杂志/单行本的某一类

只需要在填写目标ID时多个ID用半角(英文)逗号隔开即可批量下载

在批量下载时如果下载完一本之后会暂停10s防止fuz服务器因为长时间/超多次访问而被ban

### 注意

**token 固定存放在 `token.txt`**（纯文本，一行 `fuz_session_key`，已在 `.gitignore` 里）：
默认就读写它，`-t` 不写也生效。`token.txt` 不存在或内容是空的，程序会自动向您索取邮箱与密码，
登录成功后把 token 直接写回 `token.txt`，下次运行无需再输入。

* `python main.py -m 72975`：用/建 `token.txt`；
* `python main.py -m 72975 -t 0123abcd…`：直接把 **token 值**粘给 `-t` 也认——它会被写进
  `token.txt`，**不会**再按 token 的名字单独建一个文件（旧版就是那样，会冒出一个
  `0123abcd…` 这种无扩展名的垃圾文件，可以直接删掉）；
* `python main.py -m 72975 -t ""`：**游客身份**，不读也不写任何 token 文件（只能看免费部分），
  适合脚本/CI 里跑。

线程数请不要超过64，防止fuz服务器拒绝连接（如果一次性下载多个请减少至16）

如果您需要源码运行，请自行下载[Releases · protocolbuffers/protobuf (github.com)](https://github.com/protocolbuffers/protobuf/releases) 然后运行 `protoc fuz.proto --python_out .`构建API解析py后再进行正常运行（虽然已经附带了`fuz_pb2.py`）

如果您不想配置环境，可以从[releases](https://github.com/misaka10843/ComicFuz-Down/releases/)中下载供Windows的程序，或者可以下载[自动构建版本](https://github.com/misaka10843/ComicFuz-Down/actions/)，请选择最新一次打上绿勾的版本

### 如何获取ID

从url获取漫画章节/书籍/杂志id。

* `https://comic-fuz.com/manga/viewer/8525` -- 漫画取**章节Id** `8525`（`-m 8525`）
* `https://comic-fuz.com/book/25120` -- `25120`
* `https://comic-fuz.com/magazine/25812` -- `25812`

![image.png](https://s2.loli.net/2023/03/19/Z1OPVb5Ey7tTuka.png)

## 常见问题

### Q0：报 `HTTP Error 404: Not Found` + `获取相关信息出错！`

原来的 `v1/magazine_viewer_2`、`v1/book_viewer_2`、`v1/manga_viewer` 三个端点已经被官方下线，
旧版本再去请求时 API 直接返回 nginx 的 `404 Resource not found`（**跟 ID 是否正确无关**）。现在用的是：

| 类型 | 端点 |
| --- | --- |
| 杂志 | `POST /v1/magazine_viewer_3` |
| 单行本 | `POST /v1/book_viewer_3` |
| 漫画 | `POST /v1/manga_viewer_2` |

另外官方给加密页（`*.jpeg.enc`）加了取图校验：查看器接口的响应头会下发
`Set-Cookie: fuz_image_token=…`（`Domain=comic-fuz.com`，有效期 3 天），
请求 `img.comic-fuz.com` 上的加密页时必须带上它，否则**每一页都会 403**；
公开缩略图（`*.webp`）不受影响。程序会自动记住这个 token 并在下载图片时带上。

### Q1：下载时报错

如果您在下载的时候已经输出了类似以下的文字后

```bash
= ComicFuz-Extractor made with ♡ by EnkanRec Repaired and Modified by misaka10843=
Login as: xxxxxx@xxx.com
[Max]２０２３年３月号
```

出现了以下类似的报错

```python
  File ".\fuz_down.py", line 194, in download
    result = func(*args)
    with urlopen.open(IMG_HOST + image.imageUrl) as r:
  File "D:\PL\Python\Python38\lib\urllib\request.py", line 1397, in https_open
  File "D:\PL\Python\Python38\lib\urllib\request.py", line 525, in open
    response = self._open(req, data)
  File "D:\PL\Python\Python38\lib\urllib\request.py", line 542, in _open
    return self.do_open(http.client.HTTPSConnection, req,
  File "D:\PL\Python\Python38\lib\urllib\request.py", line 1357, in do_open
    result = self._call_chain(self.handle_open, protocol, protocol +
  File "D:\PL\Python\Python38\lib\urllib\request.py", line 502, in _call_chain
    raise URLError(err)
urllib.error.URLError: <urlopen error [Errno 2] No such file or directory>
    result = func(*args)
  File "D:\PL\Python\Python38\lib\urllib\request.py", line 1397, in https_open
    return self.do_open(http.client.HTTPSConnection, req,
  File "D:\PL\Python\Python38\lib\urllib\request.py", line 1357, in do_open
    raise URLError(err)
urllib.error.URLError: <urlopen error [Errno 2] No such file or directory>
```

请重新运行一次你刚刚运行的命令，这似乎是因为**线程太多或者短时间内防蚊次数过多**导致一些图片并未下载，重新运行后，程序会自动识别是否下载，然后进行补充下载(如果使用了图片压缩，可能需要重新下载，如果启动图片压缩并备份了原图，请删除压缩后的文件夹并将原图文件夹后面的_og删除再重新运行)

## More

原分支仓库：[EnkanRec/ComicFuz-Down](https://github.com/EnkanRec/ComicFuz-Down)

`.proto` is rebuild with reading form [Official protobuf in js](https://comic-fuz.com/_next/static/chunks/pages/_app-b24da103ab4a3f25b6bc.js)

自动构建程序icon：[xuzhengyi1995](https://github.com/xuzhengyi1995)/**[Comic-fuz-Downloader](https://github.com/xuzhengyi1995/Comic-fuz-Downloader)**

[tampermonkey script by CircleLiu](https://github.com/CircleLiu/Comic-Fuz-Downloader)
