from datetime import datetime

import pixie
from easy_pixie import (
    GradientDirection,
    Loc,
    draw_gradient_rect,
    draw_mask_rect,
    pick_gradient_color,
)

from peeper.config import Config
from peeper.models import BoardModel
from peeper.models.verdict import VERDICT_ALIASES
from peeper.statistics.ranking import slice_rank_data
from peeper.views.base import (
    MultiColumnRenderableSection,
    RenderableSection,
    RenderableSectionBundle,
    RoundedRenderer,
)
from peeper.views.canvas import Canvas
from peeper.views.footer import CompactLayout, Footer, FooterSpacing, FooterTypography
from peeper.views.highlights import board_title, tied_first
from peeper.views.highlights import day_label as period_label

from .sections import (
    _COLUMN_PADDING,
    _CONTENT_WIDTH,
    _SECTION_PADDING,
    _SIDE_PADDING,
    _TOP_PADDING,
    _HourlyDistributionSection,
    _RankSection,
    _SimpleTextSection,
    _SubmitDetailSection,
    _TitleSection,
)


class MiscBoardView(RoundedRenderer):
    includes_padding = True

    def __init__(self, config: Config, model: BoardModel, img_path: str,
                 separate_columns: bool = True):
        super().__init__(config)
        self.model = model
        self._board = model.stats
        self._rank_limit = model.limit
        self._date_string = model.target.isoformat()
        self._separate_columns = separate_columns
        self._gradient_color = pick_gradient_color()
        self._cache_fresh_time = model.snapshot_at
        board_type, verdict = model.mode, model.verdict
        eng_full_name = (f'{self._date_string.replace("-", ".")}  '
                         f'{config.get_config()["board_name"]} Rank List')

        self.section_title = _TitleSection(
            config, self._gradient_color.color_list[0], img_path,
            board_title(model, VERDICT_ALIASES[verdict]), eng_full_name
        )
        if board_type == "full":
            self._collect_full_sections()
        elif board_type == "now":
            self._verdict = verdict
            self._verdict_alias = VERDICT_ALIASES[verdict]
            if verdict == "Accepted":
                self._collect_now_sections()
            else:
                self._collect_verdict_sections()
        else:
            self._collect_rank_sections()

        columns = self.section_content.get_columns()
        # The original grid includes a trailing gutter. Only the outer frame is shared.
        span = (_CONTENT_WIDTH + _COLUMN_PADDING) * columns
        self._width = span + 2 * (_SIDE_PADDING - self.padding)
        self.footer = Footer.board(
            config, self._cache_fresh_time,
            CompactLayout(
                span, "#000000D0", "#00000088", "#000000D0",
                caption=self._gradient_color.name,
                # Keep the original first-column measure even on three-column boards.
                tip_span=_CONTENT_WIDTH + _COLUMN_PADDING,
                spacing=FooterSpacing(
                    top=0, tip_line=48, after_tip=72, tip_title_offset=0, tip_offset=8, tip_gap=12,
                    details=66, bottom=205, credit_offset=18,
                ),
                typography=FooterTypography(
                    tip_title=36, generator=36, generator_weight="H", version=20,
                    detail=20, detail_weight="B", copyright=16,
                    copyright_weight="H", copyright_color="#00000048", punctuation=".",
                ),
            ),
        )

    def _collect_full_sections(self):
        day_label = period_label(self.model)
        rank_data = self.model.rankings
        rank_hint = "累计过题数为估算值" if self.model.estimated else None
        if self.model.fallback_at:
            rank_hint = (f'{day_label}榜单数据过时，'
                         f'当前榜单取自次日本地缓存（{self.model.fallback_at:%Y-%m-%d %H:%M}）')
        has_ac_submission = bool(self._board.total_board)

        section_submission_none = _SimpleTextSection(self.config, f"{day_label}无AC提交", "记录为空")
        section_ranking_none = _SimpleTextSection(self.config, f"{day_label}排行榜为空", "暂无排行")
        is_parallel = tied_first(self._board.total_board)
        parallel_time = (datetime.fromtimestamp(self._board.total_board[0]["Accepted"][0])
                         .strftime("%H:%M:%S")) if len(self._board.total_board) > 0 else None
        parallel_text = f'于 {parallel_time} 率先通过，成为卷王中的卷王'
        section_play_of_the_oj = _SimpleTextSection(
            self.config, f"{day_label}卷王", self._board.play_of_the_oj,
            parallel_text if is_parallel else None
        )

        section_yesterday_top_5 = _RankSection(
            self.config, "过题数榜单", f"{day_label}过题数", self._board.top_five,
            top_count=5, separate_columns=self._separate_columns
        )
        section_submit_detail = _SubmitDetailSection(
            self.config, self._board.total_submits, self._board.ac_rate,
            self._board.users_submitted, self._board.verdict_data.get("verdicts"),
            avg_score=self._board.avg_score
        )
        section_hourly_distribution = _HourlyDistributionSection(
            self.config, self._board.hourly_data
        )

        first_ac_time = datetime.fromtimestamp(self._board.first_ac.at).strftime("%H:%M:%S")
        first_ac_text = f'在 {first_ac_time} 提交了 {self._board.first_ac.problem_name} 并通过.'
        section_first_ac = _SimpleTextSection(
            self.config, f"{day_label}最速通过", self._board.first_ac.user.name, first_ac_text
        )
        section_popular_problem = _SimpleTextSection(
            self.config, f"{day_label}最受欢迎的题目",self._board.popular_problem[0],
            f'共有 {self._board.popular_problem[1]} 个人提交本题'
        )
        section_total_rank_top_10 = _RankSection(
            self.config, "训练榜单", "题数排名", rank_data,
            hint=rank_hint, top_count=10, separate_columns=self._separate_columns
        )
        section_yesterday_full = _RankSection(
            self.config, "完整榜单", f"{day_label} OJ 总榜", self._board.total_board,
            separate_columns=self._separate_columns
        )

        section_content: list[RenderableSection] = []
        if not has_ac_submission:
            section_content.append(section_submission_none)
            if self._board.total_submits:
                section_content.extend([section_submit_detail, section_hourly_distribution])
        else:
            section_content.extend([
                section_play_of_the_oj, section_yesterday_top_5,
                RenderableSectionBundle(
                    self.config, [section_submit_detail, section_hourly_distribution],
                    _SECTION_PADDING
                ), section_first_ac, section_popular_problem
            ])

        section_content.append(section_ranking_none if len(rank_data) == 0 else
                               section_total_rank_top_10)
        if has_ac_submission:
            section_content.append(section_yesterday_full)

        self.section_content = MultiColumnRenderableSection(
            self.config, section_content, _CONTENT_WIDTH, _SECTION_PADDING, _COLUMN_PADDING
        )

    def _collect_now_sections(self):
        rank_data = self.model.rankings
        has_ac_submission = bool(self._board.total_board)

        section_submission_none = _SimpleTextSection(
            self.config, "记录为空", f"今日无{self._verdict_alias}提交"
        )
        section_ranking_none = _SimpleTextSection(
            self.config, "暂无排行", "当前排行榜为空"
        )
        section_today_tops = _RankSection(
            self.config, "过题数榜单", "今日过题数",
            self._board.total_board, self._verdict,
            separate_columns=self._separate_columns
        )
        section_submit_detail = _SubmitDetailSection(
            self.config, self._board.total_submits, self._board.ac_rate,
            self._board.users_submitted, self._board.verdict_data.get("verdicts"),
            avg_score=self._board.avg_score
        )
        section_hourly_distribution = _HourlyDistributionSection(
            self.config, self._board.hourly_data
        )

        first_ac_time = datetime.fromtimestamp(self._board.first_ac.at).strftime("%H:%M:%S")
        first_ac_text = f'在 {first_ac_time} 提交了 {self._board.first_ac.problem_name} 并通过.'
        section_first_ac = _SimpleTextSection(
            self.config, "今日最速通过", self._board.first_ac.user.name, first_ac_text
        )
        section_total_rank_top_5 = _RankSection(
            self.config, "训练榜单", "题数排名",
            rank_data, self._verdict, top_count=5,
            hint='为存在"重复提交往日已AC的题目"条件下的过题数理论值' if self.model.estimated else None,
            separate_columns=self._separate_columns
        )

        section_content: list[RenderableSection] = []
        if not has_ac_submission:
            section_content.append(section_submission_none)
            if self._board.total_submits:
                section_content.extend([section_submit_detail, section_hourly_distribution])
        else:
            section_content.extend([
                section_today_tops,
                RenderableSectionBundle(
                    self.config, [section_submit_detail, section_hourly_distribution],
                    _SECTION_PADDING
                ), section_first_ac
            ])

        section_content.append(section_ranking_none if len(rank_data) == 0 else
                               section_total_rank_top_5)

        self.section_content = MultiColumnRenderableSection(
            self.config, section_content, _CONTENT_WIDTH, _SECTION_PADDING, _COLUMN_PADDING
        )

    def _collect_verdict_sections(self):
        rank_data = slice_rank_data(self._board.total_board, 10)

        section_ranking_none = _SimpleTextSection(
            self.config, "暂无排行", "当前排行榜为空"
        )
        matches = self._board.verdict_data.get("verdicts", {}).get(self._verdict, 0)
        prop_val = matches / self._board.total_submits if self._board.total_submits else 0.0
        section_submit_detail = _SubmitDetailSection(
            self.config, self._board.total_submits, prop_val,
            verdict_prop_title=f"{self._verdict_alias} 占比（{matches} 次）"
        )
        section_today_top_10 = _RankSection(
            self.config, "分类型提交榜单", f"{self._verdict_alias} 排行榜",
            rank_data, self._verdict,
            top_count=10, separate_columns=self._separate_columns
        )

        section_content = [
            section_submit_detail,
            section_today_top_10 if rank_data else section_ranking_none,
        ]

        self.section_content = MultiColumnRenderableSection(
            self.config, section_content, _CONTENT_WIDTH, _SECTION_PADDING, _COLUMN_PADDING
        )

    def _collect_rank_sections(self):
        rank_data = self.model.rankings
        section_ranking_none = _SimpleTextSection(
            self.config, "暂无排行", "当前排行榜为空"
        )
        section_total_rank_tops = _RankSection(
            self.config, "训练榜单", "题数排名",
            rank_data, top_count=self._rank_limit,
            hint='为存在"重复提交往日已AC的题目"条件下的过题数理论值' if self.model.estimated else None,
            separate_columns=self._separate_columns
        )
        section_content = [section_ranking_none if len(rank_data) == 0 else
                           section_total_rank_tops]
        self.section_content = MultiColumnRenderableSection(
            self.config, section_content, _CONTENT_WIDTH, _SECTION_PADDING, _COLUMN_PADDING
        )

    def _render_content(self) -> pixie.Image:
        render_sections = [self.section_title, self.section_content]
        width = self._width
        footer_top = (_TOP_PADDING + sum(section.get_height() for section in render_sections)
                      + _SECTION_PADDING * len(render_sections))
        height = footer_top + self.footer.height - self.padding
        canvas = Canvas(width + 2 * self.padding, height + 2 * self.padding)
        img = canvas.image
        background = Loc(self.padding, self.padding, width, height)

        draw_gradient_rect(img, background, self._gradient_color,
                           GradientDirection.DIAGONAL_LEFT_TO_RIGHT)
        draw_mask_rect(img, background, (255, 255, 255, 178))

        current_x = _SIDE_PADDING
        current_y = _TOP_PADDING - _SECTION_PADDING

        for section in render_sections:
            current_y += _SECTION_PADDING
            current_y = section.render(img, current_x, current_y)

        self.footer.draw(canvas, current_x, footer_top)

        return img
