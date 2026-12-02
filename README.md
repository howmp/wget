# wget

Windows 最小 wget。`wget.exe` **347 字节**，兼容 **Win7 SP1 x64** 和 **Win11**；只依赖 Python 3 构建，不需要 VC6、编译器、SDK 或 CRT。

## 构建

```bat
python build.py
```

生成 `wget.exe`（347 字节，直接提交在仓库里）。

```bat
python test.py
```

冒烟测试：构建到临时目录，启动本地 HTTP 服务，验证大小、下载、退出码和带空格的路径。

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

## 347 字节是怎么来的

`build.py` 生成一个单 section 的 PE32：

- `e_lfanew = 0x20`：NT 头折进 DOS header，`SizeOfCode` 同时充当 `e_lfanew`；
- `SizeOfOptionalHeader = 0xB0`，节表前移到 `0xE8`；
- `FileAlignment = 0x200`、`SectionAlignment = 0x1000`；
- `PointerToRawData = 0x40`：小于 `0x200`，加载器会向下取整到 0，把整个文件映射进 section；
- `SizeOfRawData = 0x11B`（文件大小减 `0x40`），加载器会补回 `0x40` 到文件末尾；
- `SizeOfHeaders = 0x15B`（整个文件大小），section 因此也覆盖 PE 头；
- `NumberOfRvaAndSizes = 2`：设成 16 时，加载器会把描述符后面的字节当成其它数据目录解析，出现 `0xC000007B`；
- 导入描述符从 `0xA4` 开始；IAT1 放进 shell32 描述符内部，IAT2 放进节表 reloc/line，IAT3 放进 DataDirectory[0]；
- 节表和空描述符尾部重叠，空描述符的 Name 必须保持 0；
- 代码 56 字节：`push [eax+8]` / `push [eax+4]` 直推，`xor ecx` 复用三个 NULL 参数，`cmp byte [esp],3` 做 argc 检查；
- 下载完成后调用 `kernel32!ExitProcess`，避免 Win7 上 urlmon 工作线程把进程挂住。

布局：

| 文件偏移 / RVA | 内容 |
| --- | --- |
| `0x000..0x0E7` | DOS/PE/COFF/可选头（`e_lfanew=0x20`，`SizeOfOptionalHeader=0xB0`） |
| `0x0E8..0x10F` | 节表（与空描述符尾部重叠；usage 覆盖 name 低 4 字节） |
| `0x1002..0x1014` | `"CommandLineToArgvW"`（文件 `0x002..0x014`） |
| `0x1015..0x101D` | `"kernel32"`（文件 `0x015..0x01D`） |
| `0x1028..0x1033` | `"ExitProcess"`（文件 `0x028..0x033`） |
| `0x1040..0x1046` | `"urlmon"`（文件 `0x040..0x046`） |
| `0x104C..0x1053` | `"shell32"`（文件 `0x04C..0x053`） |
| `0x10A4..0x10F3` | 导入描述符（IAT1 在 shell32 描述符内） |
| `0x10A8` / `0x1100` / `0x1098` | 三个 IAT（shell32 / urlmon / kernel32） |
| `0x1110..0x1147` | 代码（文件 `0x110..0x147`） |
| `0x1148..0x115A` | `"URLDownloadToFileW"`（文件 `0x148..0x15A`） |
| `0x10E4..0x10EB` | usage（空描述符内部，文件 `0xE4..0xEB`） |

## 加载器实验结论（Win7 / Windows 11 26200）

- **入口点必须在 section 内**。入口 RVA 落在 section 外时，`0xC000007B` 或运行时 AV。
- **Win7 不接受低对齐**：`SA=FA=4` 的布局会以 `0xC0000018` 退出；347 版本用 `FA=0x200`、`SA=0x1000`。
- **`PointerToRawData < 0x200` 会向下取整到 0**：`0x40` 可以合法地把整个文件映射进 section。
- **`SizeOfRawData` 不要求按 `FileAlignment` 对齐**：设成 `文件大小 - 0x40`，加载器会补回 `0x40`。
- **`SizeOfHeaders` 可以直接等于文件大小**，section 覆盖 PE 头也没问题。
- **`NumberOfRvaAndSizes = 2`**：设成 16 时，描述符后面的字节会被当成其它数据目录，导致 `0xC000007B`。
- **stack/heap 和 OS/Image/Subsystem 版本字段会被校验**：不要把代码或字符串放到这些字段。
- **Win7 下载后要显式退出**：不调用 `ExitProcess` 时，文件已经写完但进程会被 urlmon 的工作线程挂住。
- 页保护最终按 section 属性生效，不需要 RWX；本构建的 section 是 `R+X`。

## 体积历史

| 日期 | 大小 | 说明 |
| --- | --- | --- |
| 2024-12-13 | 862 | VC6 构建 + 手工 patch |
| 2026-12-02 | 347 | Python 直接构造 PE，Win7/Win11 兼容 |

347 是当前仓库版本。继续压缩可以尝试 `SizeOfOptionalHeader=0xA8`（预计 ~339）或手工导入解析；ordinal 不可用，因为 Win7 和 Win11 的导出序号并不一致。

### 2024年12月13日

根据大佬 [Laster-dev](https://github.com/Laster-dev) 的指点，优化大小：1024 -> 862。
