import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.i18n import format_eur_localized  # noqa: E402
from app.ui import current_translator  # noqa: E402
from db.local import open_local_database  # noqa: E402
from db.repo import Repository  # noqa: E402
from db.settings import load_settings, save_settings  # noqa: E402
from engine.models import ReviewStatus  # noqa: E402
from engine.money import to_cents  # noqa: E402
from engine.settings import (  # noqa: E402
    SETTINGS_CATALOG,
    SettingKind,
    SettingState,
    settings_groups,
    unverified_settings,
)
from rulebook import load_iva_rules  # noqa: E402

STATUS_OPTIONS = (
    ReviewStatus.UNKNOWN,
    ReviewStatus.MY_ASSUMPTION,
    ReviewStatus.PROFESSIONAL_CONFIRMED,
)

translator = current_translator()
STATUS_LABELS = {
    ReviewStatus.UNKNOWN: translator.t("settings.status_unknown"),
    ReviewStatus.MY_ASSUMPTION: translator.t("settings.status_my_assumption"),
    ReviewStatus.PROFESSIONAL_CONFIRMED: translator.t("settings.status_professional"),
}


def load_current_settings() -> dict[str, SettingState]:
    connection = open_local_database()
    try:
        return load_settings(Repository(connection))
    finally:
        connection.close()


def save_group(states: list[SettingState]) -> None:
    connection = open_local_database()
    try:
        save_settings(Repository(connection), states)
    finally:
        connection.close()


def parse_eur(value: str) -> int:
    try:
        return to_cents(Decimal(value.strip()))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(translator.t("helper.iva.invalid")) from exc


def render_group_helper(group: str, states: dict[str, SettingState]) -> None:
    if group == "iva":
        raw = st.text_input(
            translator.t("helper.iva.turnover_label"),
            key="helper_iva_turnover",
        )
        rules = load_iva_rules(2026)
        st.caption(
            translator.t(
                "helper.iva.threshold",
                amount=format_eur_localized(
                    rules.services_eligibility_threshold_cents,
                    translator.language,
                ),
            )
        )
        if raw.strip():
            try:
                turnover = parse_eur(raw)
            except ValueError as exc:
                st.warning(str(exc))
            else:
                if turnover <= rules.services_eligibility_threshold_cents:
                    st.info(translator.t("helper.iva.eligible"))
                else:
                    st.warning(translator.t("helper.iva.not_eligible"))
        if states["iva.credit_handling"].value == "refund_request":
            st.warning(translator.t("helper.iva.refund_unsupported"))
        if states["iva.acconto_method"].value == "analitico":
            st.warning(translator.t("helper.iva.analytic_unsupported"))
    elif group == "inps":
        if states["inps.profile"].value != "not_other_coverage_not_pensioner":
            st.warning(translator.t("helper.inps.unsupported"))
    elif group == "income":
        included = []
        for key in (
            "income.include_net_fees",
            "income.include_cassa_rivalsa",
            "income.include_bollo",
        ):
            if states[key].value:
                included.append(translator.t(f"setting.{key}.label"))
        components = ", ".join(included) if included else translator.t("helper.income.none")
        st.info(translator.t("helper.income.included", components=components))
    elif group == "impatriati":
        if (
            states["impatriati.enabled"].value
            and not states["impatriati.eligibility_confirmed"].value
        ):
            st.warning(translator.t("helper.impatriati.not_confirmed"))
    elif group == "planning":
        raw_buffer = states["planning.safety_buffer_eur"].value
        raw_draw = states["planning.owner_draw_monthly_eur"].value
        buffer = format_eur_localized(to_cents(Decimal(raw_buffer)), translator.language)
        draw = format_eur_localized(to_cents(Decimal(raw_draw)), translator.language)
        st.info(
            translator.t(
                "helper.planning.summary",
                months=states["planning.horizon_months"].value,
                lag=states["planning.collection_lag_days"].value,
                buffer=buffer,
                draw=draw,
            )
        )


def render_value_widget(state: SettingState, label: str):
    definition = state.definition
    widget_key = f"setting_{definition.key}"
    help_text = translator.t(f"setting.{definition.key}.description")
    if definition.kind is SettingKind.TOGGLE:
        return st.toggle(
            label,
            value=bool(state.value),
            help=help_text,
            key=widget_key,
        )
    if definition.kind is SettingKind.SELECT:
        choice_values = [choice.value for choice in definition.choices]
        option_labels = {
            choice.value: translator.t(choice.label_key) for choice in definition.choices
        }
        index = choice_values.index(str(state.value)) if str(state.value) in choice_values else 0
        return st.selectbox(
            label,
            options=choice_values,
            index=index,
            format_func=lambda option, labels=option_labels: labels[option],
            help=help_text,
            key=widget_key,
        )
    if definition.kind is SettingKind.INTEGER:
        return st.number_input(
            label,
            min_value=0,
            step=1,
            value=int(state.value),
            help=help_text,
            key=widget_key,
        )
    return st.text_input(
        label,
        value=str(state.value),
        help=help_text,
        key=widget_key,
    )


st.title(translator.t("settings.title"))
st.caption(translator.t("settings.caption"))

states = load_current_settings()
unverified = unverified_settings(states.values())
metrics = st.columns(3)
metrics[0].metric(translator.t("metrics.settings"), len(states))
metrics[1].metric(
    translator.t("metrics.verified"),
    len(states) - len(unverified),
)
metrics[2].metric(translator.t("metrics.unverified"), len(unverified))
if unverified:
    st.warning(translator.t("settings.unverified_warning", count=len(unverified)))
st.caption(translator.t("settings.review_help"))
st.caption(translator.t("settings.status_legend"))

only_unverified = st.toggle(
    translator.t("settings.only_unverified"),
    value=False,
)

for group in settings_groups():
    definitions = [item for item in SETTINGS_CATALOG if item.group == group]
    group_states = [states[definition.key] for definition in definitions]
    group_unverified = unverified_settings(group_states)
    if only_unverified and not group_unverified:
        continue

    st.header(translator.t(f"group.{group}.label"))
    if group_unverified:
        st.caption(
            translator.t(
                "settings.group_unverified_count",
                count=len(group_unverified),
            )
        )
    with st.expander(translator.t("settings.help_title")):
        st.write(translator.t(f"group.{group}.help"))

    render_group_helper(group, {state.definition.key: state for state in group_states})

    with st.form(f"settings_{group}"):
        edited: list[SettingState] = []
        for state in group_states:
            definition = state.definition
            marker = "🔺" if state.red_flag else "✅"
            label = f"{marker} {translator.t(f'setting.{definition.key}.label')}"
            with st.container(border=True):
                value_column, status_column = st.columns([3, 2])
                with value_column:
                    value = render_value_widget(state, label)
                with status_column:
                    status = st.selectbox(
                        translator.t("settings.verification_status"),
                        options=STATUS_OPTIONS,
                        index=STATUS_OPTIONS.index(state.status),
                        format_func=lambda option: STATUS_LABELS[option],
                        label_visibility="collapsed",
                        key=f"status_{definition.key}",
                    )
                with st.expander(translator.t("settings.advanced")):
                    note = st.text_input(
                        translator.t("settings.source_note"),
                        value=state.source_note,
                        key=f"note_{definition.key}",
                    )
            edited.append(
                SettingState(
                    definition=definition,
                    value_json=json.dumps(value),
                    status=status,
                    source_note=note,
                )
            )

        submitted = st.form_submit_button(
            translator.t("settings.save_section"),
            type="primary",
        )

    if submitted:
        try:
            save_group(edited)
        except Exception as exc:
            st.error(translator.t("settings.save_error", error=exc))
        else:
            st.success(translator.t("settings.saved"))
            st.rerun()
