# 主题字体

每套主题使用一个字体族。渲染器按需加载本地文件，运行时无需联网或安装系统字体。

| 主题 | 字体与来源 | 使用的字重 | 许可 |
| --- | --- | --- | --- |
| Misc、朝夕 | [Na1co Sans](https://github.com/Floating-Ocean/na1co-sans/tree/6598bdde1e4db1ea4c310cc224832193f035abd0) | Regular、Medium、Bold、Black | [SIL OFL 1.1](https://github.com/Floating-Ocean/na1co-sans/blob/6598bdde1e4db1ea4c310cc224832193f035abd0/OFL.txt) |
| 赛点晨报 | [Adobe 思源宋体 2.003R](https://github.com/adobe-fonts/source-han-serif/tree/7889f11bf31170b5d092a083b357c8c8130f89e0/SubsetOTF/CN) | Medium、Heavy | [SIL OFL 1.1](SourceHanSerifCN/OFL.txt) |
| 苔庭 | [Cyano Hao 资源圆体 0.990](https://github.com/CyanoHao/Resource-Han-Rounded/releases/tag/v0.990) | Medium、Heavy | [SIL OFL 1.1](ResourceHanRoundedCN/OFL.txt) |

Na1co Sans 由 Git 子模块锁定。在仓库根目录运行 `git submodule update --init --recursive` 即可取回。

思源宋体取自 `SubsetOTF/CN`，资源圆体取自发行包 `RHR-CN-0.990.7z`。构建时校验三套主题字体所用的八个文件与许可。更新时请对照上游版本，同时更新 [SHA-256 校验值](SHA256SUMS)。在本目录执行以下任一命令即可校验。

```sh
sha256sum -c SHA256SUMS     # Linux
shasum -a 256 -c SHA256SUMS # macOS
```

思源宋体 © 2017–2024 Adobe，保留字体名称 Source。资源圆体 © 2018–2019 Cyano Hao，部分字形 © 2014、2015、2018 Adobe。各字体沿用各自的许可证。
