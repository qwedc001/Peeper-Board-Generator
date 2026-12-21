# 主题字体

目录名去掉字体族名称中的空格，代码保留原始字体族名称，文件保留上游名称。渲染时无需联网或安装系统字体。

| 目录 | 主题 | 文件 | 来源与许可 |
| --- | --- | --- | --- |
| `SarasaUISC` | Misc、夜航中文及默认回退 | `SarasaUiSC-{Regular,SemiBold,Bold}.ttf` | [更纱黑体 1.0.44，UI SC 无微调版](https://github.com/be5invis/Sarasa-Gothic/releases/tag/v1.0.44) · [SIL OFL 1.1](SarasaUISC/OFL.txt) |
| `Outfit` | Misc、夜航西文及数字 | `Outfit-{Light,Regular,Medium,SemiBold}.ttf` | [Google Fonts Outfit 1.100](https://github.com/google/fonts/tree/main/ofl/outfit) · [SIL OFL 1.1](Outfit/OFL.txt) |
| `SourceHanSerifCN` | 赛点晨报 | `SourceHanSerifCN-{Medium,Heavy}.otf` | [Adobe 思源宋体 2.003](https://github.com/adobe-fonts/source-han-serif/tree/release/SubsetOTF/CN) · [SIL OFL 1.1](SourceHanSerifCN/OFL.txt) |
| `ResourceHanRoundedCN` | 苔庭 | `ResourceHanRoundedCN-{Medium,Heavy}.ttf` | [Cyano Hao 资源圆体 0.990](https://github.com/CyanoHao/Resource-Han-Rounded/releases/tag/v0.990) · [SIL OFL 1.1](ResourceHanRoundedCN/OFL.txt) |

更纱黑体取自 `SarasaUiSC-TTF-Unhinted-1.0.44.7z`。Outfit 由 fontTools 的 `instantiateVariableFont` 从 `Outfit[wght].ttf` 导出 300、400、500、600 四个静态实例，使用 `updateFontNames=True` 更新字重名称。运行时无需 fontTools。

| 渲染字重 | L | R | M | B | H |
| --- | --- | --- | --- | --- | --- |
| Sarasa UI SC | Regular | Regular | Regular | SemiBold | Bold |
| Outfit | Light | Regular | Light | Regular | SemiBold |

为平衡西文放大后的笔画粗细，正文（M）使用 Outfit Light，强调文字（B）使用 Outfit Regular。Misc 的排名用户名和折叠提示均使用 B。

思源宋体 © 2017–2024 Adobe，保留字体名称 Source。资源圆体 © 2018–2019 Cyano Hao，部分字形 © 2014、2015、2018 Adobe。各字体使用各自的许可证。
