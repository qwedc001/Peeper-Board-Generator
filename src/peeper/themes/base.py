"""主题绑定只接收展示模型和已准备好的素材，不持有平台配置或会话。"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from random import Random

from peeper.models import UserCardInfo
from peeper.models.view import BoardViewDataModel, UserCardViewDataModel

ViewModel = BoardViewDataModel | UserCardViewDataModel | UserCardInfo


@dataclass(frozen=True)
class RenderContext:
    source: str
    now: datetime
    logo: str | None = None
    avatar: str | None = None
    tip: str = ""
    options: Mapping[str, object] = field(default_factory=dict)
    rng: Random | None = None


@dataclass(frozen=True)
class TemplateView:
    template: str
    values: dict


def card_fields(card: UserCardViewDataModel | UserCardInfo) -> dict:
    def clean(fields):
        return tuple(part for part in map(str.strip, fields) if part)

    return {
        "card": card,
        "timeline": clean(card.timeline),
        "social": clean(card.social),
        "metrics": tuple(card.iter_metrics()) if isinstance(card, UserCardInfo) else card.metrics,
    }


class BaseTheme:
    """只有模板时直接使用。需要派生字段的主题可覆盖 fields。"""

    board_options: tuple[str, ...] = ()
    card_options: tuple[str, ...] = ()

    def fields(self, model: ViewModel, context: RenderContext) -> dict:
        return {}

    def bind(self, template: str, model: ViewModel, context: RenderContext) -> TemplateView:
        values = {
            "source": context.source,
            "now": context.now,
            "logo": context.logo,
            "tip": context.tip,
            "snapshot_at": None,
        }
        if isinstance(model, BoardViewDataModel):
            values.update(board=model, snapshot_at=None if model.data.stale else model.data.snapshot_at)
        else:
            values.update(card_fields(model), avatar=context.avatar)
        values.update(self.fields(model, context))
        return TemplateView(template, values)


@dataclass(frozen=True)
class ResolvedView:
    name: str
    template: str
    theme: BaseTheme

    @property
    def options(self) -> tuple[str, ...]:
        return self.theme.card_options if self.template.endswith("/user_card.html") else self.theme.board_options

    def bind(self, model: ViewModel, context: RenderContext) -> TemplateView:
        return self.theme.bind(self.template, model, context)
