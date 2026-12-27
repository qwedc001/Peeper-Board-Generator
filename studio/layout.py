"""将 Takumi 出图时的布局框对应到可编辑的模板元素。"""

from lxml import html
from takumi_py import MeasuredNode

from peeper.rendering.engine import Engine


def _match(node: MeasuredNode, probe: MeasuredNode, parent_shear=0.0):
    # 匿名文本框、伪元素没有标号，不能按 DOM 遍历顺序直接配对。
    shear = probe.transform[2]
    key = shear - parent_shear
    if key > 0 and key.is_integer():
        yield str(int(key)), node
    if len(node.children) == len(probe.children):
        for child, marker in zip(node.children, probe.children, strict=True):
            yield from _match(child, marker, shear)


def _text_box(parent: MeasuredNode, text: str):
    """仅当行内元素独占父框的文字时，才能用实际字形行还原该元素的位置。"""
    runs = parent.runs
    if not text or "".join(run.text for run in runs).strip() != text:
        return None
    left = min(run.x for run in runs)
    top = min(run.y for run in runs)
    width = max(run.x + run.width for run in runs) - left
    height = max(run.y + run.height for run in runs) - top
    a, b, c, d, x, y = parent.transform
    return a, b, c, d, x + a * left + c * top, y + b * left + d * top, width, height


def inspect_layout(engine: Engine, source: str, layout: MeasuredNode, ratio: float, diagonal: str):
    document = html.document_fromstring(source)
    if diagonal:
        style = html.Element("style")
        style.text = diagonal
        document.head.append(style)

    elements = document.xpath("//body//*[not(ancestor::svg)]")
    for key, element in enumerate(elements, 1):
        element.set("data-studio", str(key))
    markup = html.tostring(document, encoding="unicode")

    # takumi-py 的 MeasuredNode 不带标签名和属性。只在测量副本里给元素
    # 加水平错切标记。嵌套的错切系数相加，减去父级系数即可读出元素编号。
    # 标记不参与出图，所有坐标、尺寸和变换均取自未经修改的原始布局。
    for key, element in enumerate(elements, 1):
        original = element.get("style", "")
        element.set("style", f"{original};transform:matrix(1,0,{key},1,0,0)!important")
    probe = engine.measure(html.tostring(document, encoding="unicode"), round(layout.width), ratio=ratio)
    nodes = dict(_match(layout, probe))
    boxes = {}
    for element in elements:
        key = element.get("data-studio")
        node = nodes.get(key)
        if node is not None:
            boxes[key] = (*node.transform, node.width, node.height)
        elif parent := nodes.get(element.getparent().get("data-studio")):
            # 例如晨报的 h2 > span 被合并进了标题的文本行。
            box = _text_box(parent, element.text_content().strip())
            if box:
                boxes[key] = box
    return {"html": markup, "boxes": boxes, "ratio": ratio}
