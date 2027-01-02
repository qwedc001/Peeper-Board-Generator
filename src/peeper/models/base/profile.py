from decimal import Decimal

from peeper.models.base.model import Model

from .submission import SubmissionData
from .user import UserData


class UserProfileData(Model, frozen=True):
    """平台提供的资料。今日提交用于统计，最近提交可以跨日。"""

    user: UserData
    platform_name: str
    data_source: str = ""
    logo_url: str = ""
    rating: Decimal | None = None
    rank: int | None = None
    solved: int | None = None
    submissions: tuple[SubmissionData, ...] = ()
    recent_submissions: tuple[SubmissionData, ...] = ()
