# wget

Windows 最小 wget。`wget.exe` **328 字节**，只依赖 Python 3 构建，不需要 VC6、编译器、SDK 或 CRT。

## 构建

```bat
python build.py
```

生成 `wget.exe`（328 字节，直接提交在仓库里）。

```bat
python test.py
```

冒烟测试：构建到临时目录，启动本地 HTTP 服务，验证下载、退出码和带空格的路径。

## 使用

```bat
wget.exe url filepath
wget.exe https://www.qq.com 1.html
```

退出码：

| 退出码 | 含义 |
| --- | --- |
| 0 | 下载成功 |
| 1 | 参数不足 |
| 2 | 下载失败 |

为了体积，不再打印 `usage:` / `download error` 文本。

### 缓存

加一个随机参数即可绕过缓存：

```bat
wget.exe "https://www.qq.com/?ts=11111" 1.html
```

## 328 字节是怎么来的

`build.py` 生成一个只有 1 个 section 的 PE32：

- `SizeOfHeaders = 4`，section 的 `VirtualAddress = PointerToRawData = 4`，直接覆盖整个文件；
- 因此 PE 头本身也落在这个 section 的 RVA 范围内，头里的空闲字段可以放代码/数据；
- 入口点 `0x004`，位于 DOS header 的保留字段区；
- `SizeOfOptionalHeader = 0xC8`（不是常见的 0xE0），节表随之前移到 `0x120`；
- DLL 名省略 `.dll`，加载器会自动补全；
- shell32 的 IAT 放进空的导入描述符里，urlmon 的 IAT 放进节表的 reloc/line 字段；
- IAT 的 hint/name 指针指向字符串前 2 字节，借用的 WORD 作为被忽略的 hint；
- 函数名字符串一直写到节表 name 字段，文件结束于 section header 末尾。

布局：

| 文件偏移 | 内容 |
| --- | --- |
| `0x004..0x039` | 机器码（DOS header 保留区） |
| `0x048..0x04E` | `"urlmon"`（COFF 头空闲字段） |
| `0x04F..0x053` | usage 分支 |
| `0x060..0x067` | `"shell32"`（可选头空闲字段） |
| `0x0C8..0x103` | 导入描述符（DataDirectory[2..15]） |
| `0x0F8..0x0FF` | shell32 IAT（空描述符内部） |
| `0x102..0x127` | `CommandLineToArgvW` / `URLDownloadToFileW` 的 hint/name |
| `0x120..0x147` | 节表（name 字段被字符串覆盖） |
| `0x138..0x13F` | urlmon IAT（节表 reloc/line 字段） |

程序逻辑：

1. 从 PEB 取 `ProcessParameters->CommandLine`（UTF-16）；
2. `CommandLineToArgvW` 拆参数（stdcall，处理引号/反斜杠）；
3. `URLDownloadToFileW(0, url, file, 0, 0)`；
4. `S_OK` 返回 0，否则返回 2；参数不足返回 1。

## 加载器实验结论（Windows 11 26200）

为了把代码放进 PE 头，实测了以下边界：

- **入口点必须在 section 内**。入口 RVA 落在 section 外时，`0xC000007B` 或运行时 AV。
- **头页是否可执行取决于 section 覆盖范围**。让 section 从 RVA 4 开始覆盖整个文件后，入口 `0x004` 和头里的代码可以正常执行。
- **`SectionAlignment` 可以小于 0x1000**，但此时 `FileAlignment` 必须等于它。`SA=FA=4 / 0x10 / 0x20` 都能加载；`SA=0x200 + FA=0x20` 被拒绝。
- **`SizeOfHeaders` 不要求按 0x200 对齐**，`4` 也可以。
- **导入目录本身必须在 section 覆盖的 RVA 内**；只把 hint/name 字符串放在头里、描述符留在 section 是可行的。
- **DLL 名可以不带 `.dll`**，加载器会补全。
- **空导入描述符只依赖 `Name == 0`**；`FirstThunk`、`ForwarderChain` 等字段可以复用为 IAT/字符串，不影响终止判断。
- **`SizeOfOptionalHeader` 可以小于 0xE0**；`NumberOfRvaAndSizes = 2` 时，后面未使用的目录区只是可选头 padding，可以自由使用。
- 页保护最终按 section 属性生效，不需要 RWX；本构建的 section 是 `R+X`。

这套布局依赖上述加载器行为；如果目标系统更老或加载器策略不同，需要换回传统 PE 布局。

## 更新记录

| 日期 | 大小 | 说明 |
| --- | --- | --- |
| 2024-12-13 | 862 | VC6 构建 + 手工 patch |
| 2026-12-02 | 328 | Python 直接构造 PE |

### 2026年12月2日

- 仓库只保留 Python 构建脚本（`build.py`、`test.py`）和本 README；删除 VC6 工程、C 源码和预编译二进制。
- 用 `CommandLineToArgvW` + `URLDownloadToFileW` 取代 `__getmainargs` + `printf`，不再依赖 msvcrt。
- `build.py` 直接构造 PE，代码/导入表/字符串放进 PE 头；可选头缩到 `0xC8`、DLL 名去掉 `.dll`、IAT 复用空描述符和节表字段、hint 与字符串重叠。
- 体积：**862 -> 328 字节**（中间版本 364 字节）。

### 2024年12月13日

根据大佬 [Laster-dev](https://github.com/Laster-dev) 的指点，优化大小：1024 -> 862。
