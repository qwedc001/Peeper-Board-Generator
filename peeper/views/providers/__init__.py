"""将业务 Model 转换成 XML View 所需的数据。

Provider 只准备绑定字段。模板加载、图片处理和绘制由 Layout 负责。
"""


def canvas_width(props, expansion=0):
    span = int(props.get("dimen.span", 1080)) + expansion
    return span + 2 * int(props.get("dimen.margin", 60))
