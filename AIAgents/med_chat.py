"""Ask a question or chat with a local Ollama model.

Requires: pip install ollama
Pull a model first, for example: ollama pull medgemma1.5:4b
Ask one question: python med_chat.py "What can cause a persistent cough?"
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Literal

from agno.agent import Agent
from agno.models.ollama import Ollama
from pydantic import BaseModel, Field, field_validator, model_validator


class HomeRemedy(BaseModel):
    remedy: str = Field(description="The home remedy or self-care measure")
    applies_to: str = Field(description="The symptom or cause for which this measure may help; avoid universal claims")
    possible_benefit: str = Field(description="What symptom it may help and why")
    safe_use: str = Field(description="Application or activity instructions; leave all timing to duration_minutes")
    duration_minutes: int | None = Field(
        default=None, ge=1, le=20, description="Single maximum duration per application in minutes; null if not applicable"
    )
    cautions: list[
        Literal[
            "protect_skin_from_direct_heat_or_cold",
            "avoid_excessive_application",
            "stop_if_pain_increases",
            "seek_assessment_for_hot_swollen_joint_or_fever",
            "seek_advice_for_reduced_sensation_or_circulation",
            "seek_advice_before_new_exercise",
        ]
    ] = Field(max_length=3, description="Choose only specific, applicable safety cautions from this list")
    evidence_quality: Literal["good_for_specific_condition", "limited_or_uncertain", "not_established"] = Field(
        description="Strength of evidence for the stated condition, not just biological plausibility"
    )
    evidence_limits: str = Field(description="Limits or uncertainty in the evidence")

    @field_validator("cautions")
    @classmethod
    def remove_duplicate_cautions(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(value))

    @model_validator(mode="after")
    def reject_unsupported_therapy_warnings(self) -> "HomeRemedy":
        method = self.remedy.casefold()
        use = self.safe_use.casefold()
        if any(term in method for term in ("heat", "warm", "cold", "ice")):
            unsupported_blankets = (
                "hypertension", "high blood pressure", "heart condition", "heart disease",
                "worsen inflammation", "avoid if you have an infection", "avoid if you have a fever",
                "avoid if fever", "not recommended for chronic pain",
            )
            if any(statement in use for statement in unsupported_blankets):
                raise ValueError("Avoid unsupported blanket contraindications for heat or cold therapy")
            if re.search(r"\b\d+\s*(minutes?|mins?|hours?)\b", use):
                raise ValueError("Put the application duration in duration_minutes, not in safe_use")
        return self


HOME_REMEDY_CAUTION_TEXT = {
    "protect_skin_from_direct_heat_or_cold": "Protect skin from direct contact with heat or cold packs.",
    "avoid_excessive_application": "Avoid excessive or prolonged application.",
    "stop_if_pain_increases": "Stop if pain or skin discomfort increases.",
    "seek_assessment_for_hot_swollen_joint_or_fever": "A hot, swollen joint or fever needs medical assessment; do not rely on home care alone.",
    "seek_advice_for_reduced_sensation_or_circulation": "Ask a clinician before use if sensation or circulation is reduced in the area.",
    "seek_advice_before_new_exercise": "Ask a clinician before starting a new exercise plan when the cause is unclear or symptoms are significant.",
}


class MedicinePrecaution(BaseModel):
    medicine_or_remedy: str = Field(
        min_length=4,
        description="Name the specific medicine, product, or class; do not use generic labels such as 'drug' or 'medicine'",
    )
    risk_type: Literal["contraindication", "caution", "interaction"] = Field(
        description="Use contraindication only for a true do-not-use condition; otherwise choose caution or interaction"
    )
    precaution: str = Field(max_length=250, description="One concise, product-specific contraindication, interaction, or risk")
    action: str = Field(max_length=180, description="One concise action, such as avoid use or consult a pharmacist")

    @field_validator("medicine_or_remedy")
    @classmethod
    def require_specific_target(cls, value: str) -> str:
        generic_targets = {"drug", "medicine", "medication", "all drugs", "all medicines", "all medications"}
        if value.strip().casefold() in generic_targets:
            raise ValueError("Name the medicine, remedy, or class that the precaution applies to")
        return value

    @model_validator(mode="after")
    def distinguish_contraindication_from_caution(self) -> "MedicinePrecaution":
        risk = self.precaution.casefold()
        action = self.action.strip().rstrip(".!?").casefold()
        if self.risk_type == "contraindication" and "use with caution" in risk:
            raise ValueError("A use-with-caution warning is not an absolute contraindication")
        if action and action in risk:
            raise ValueError("Do not repeat the same advice in both precaution and action")
        return self


class MedicationRisk(BaseModel):
    risk_type: Literal["contraindication", "caution", "interaction"]
    risk: str = Field(max_length=180, description="One concise and medicine-specific risk")
    action: str = Field(max_length=140, description="One practical safety action")


class MedicineOption(BaseModel):
    name: str = Field(description="Generic name or clearly identified product")
    possible_role: str = Field(description="Potential role for a specific cause; do not imply it is suitable for everyone")
    route: Literal["topical", "oral", "other_or_unclear"] = Field(description="Formulation route; do not infer one when unknown")
    applies_to: str = Field(min_length=8, description="Specific condition or symptom pattern; do not say only 'joint pain' or 'pain'")
    evidence_quality: Literal["good_for_specific_condition", "limited_or_uncertain", "not_established"] = Field(
        description="Evidence for the stated use; do not infer clinical benefit from traditional use or mechanism"
    )
    india_availability: Literal["not_verified"] = Field(
        description="No India-specific formulary or regulatory source is supplied, so availability must remain unverified"
    )
    safety_risks: list["MedicationRisk"] = Field(
        max_length=4, description="Concise, product-specific contraindications, cautions, or interactions"
    )

    @field_validator("applies_to")
    @classmethod
    def require_condition_specific_use(cls, value: str) -> str:
        generic_uses = {"joint pain", "pain", "mild to moderate pain", "moderate pain", "general pain"}
        if value.strip().casefold() in generic_uses:
            raise ValueError("State the specific cause or symptom pattern, or do not list a medicine")
        return value


class MedicinesInIndia(BaseModel):
    otc: list[MedicineOption] = Field(max_length=2, description="Potential OTC medicines; India-specific status remains unverified")
    herbal: list[MedicineOption] = Field(max_length=2, description="Herbal products; include only with explicit evidence limits")
    ayurvedic: list[MedicineOption] = Field(max_length=2, description="Ayurvedic products; note evidence and product-quality risks")


class SymptomSubtype(BaseModel):
    pattern: Literal[
        "acute_or_chronic",
        "single_or_multiple_joints",
        "inflammatory_or_mechanical_pattern",
        "anatomic_location",
        "other_recognized_symptom_pattern",
    ] = Field(description="A recognized way to classify the symptom pattern, not an underlying disease diagnosis")
    description: str = Field(description="Describe the pattern; do not put a disease name here")

    @model_validator(mode="after")
    def reject_disease_names_as_subtypes(self) -> "SymptomSubtype":
        text = self.description.casefold()
        disease_names = ("osteoarthritis", "rheumatoid arthritis", "gout", "psoriatic arthritis", "ankylosing spondylitis")
        if any(name in text for name in disease_names):
            raise ValueError("List symptom patterns here; put underlying diseases under Causes")
        return self

    @field_validator("description")
    @classmethod
    def use_descriptive_not_question_wording(cls, value: str) -> str:
        if value.strip().endswith("?"):
            raise ValueError("Describe what the symptom pattern means; do not ask the reader a question")
        return value


class PotentialCause(BaseModel):
    name: str = Field(description="Condition, injury, or process that can cause the symptom")
    category: Literal[
        "joint_condition",
        "injury_or_overuse",
        "periarticular_tissue_condition",
        "joint_infection",
        "systemic_condition",
        "referred_pain",
        "other",
    ] = Field(description="Classify crystal arthritis such as gout as a joint condition; distinguish it from systemic or referred pain")
    explanation: str = Field(description="Briefly explain the relationship to the symptom")

    @model_validator(mode="after")
    def validate_cause_category(self) -> "PotentialCause":
        name = f"{self.name} {self.explanation}".casefold()
        if "gout" in name and self.category != "joint_condition":
            raise ValueError("Gout is a joint condition, not a referred-pain or systemic-condition category")
        if (
            "septic arthritis" in name or "joint infection" in name or "infection within a joint" in name
        ) and self.category != "joint_infection":
            raise ValueError("An infection within a joint must use the joint_infection category")
        return self


class Complication(BaseModel):
    outcome: str = Field(description="A consequence such as loss of function or joint damage, not a disease that causes pain")
    depends_on: str = Field(description="The underlying condition, duration, or circumstance required for this outcome")
    explanation: str = Field(description="Explain how the consequence may arise and avoid implying it occurs in everyone")

    @field_validator("outcome")
    @classmethod
    def outcome_must_not_be_a_cause_diagnosis(cls, value: str) -> str:
        text = value.strip().casefold()
        diagnoses = (
            "osteoarthritis", "rheumatoid arthritis", "gout", "psoriatic arthritis",
            "ankylosing spondylitis", "septic arthritis", "lupus", "fibromyalgia",
        )
        if any(text.startswith(name) for name in diagnoses):
            raise ValueError("Name a consequence, not a condition that can cause joint pain")
        return value


class CareRecommendation(BaseModel):
    urgency: Literal["emergency", "urgent", "routine"] = Field(description="Triage level for the listed warning signs")
    signs_or_situation: str = Field(description="Specific symptoms or circumstances that trigger this advice")
    action_and_timing: str = Field(description="What care to seek and how soon")

    @model_validator(mode="after")
    def age_alone_is_not_urgent(self) -> "CareRecommendation":
        text = self.signs_or_situation.casefold()
        age_terms = ("child", "children", "elderly", "older adult", "older adults")
        red_flag_terms = (
            "sudden", "severe", "hot", "warm", "swollen", "fever", "shiver", "injury",
            "fall", "deformity", "unable to bear weight", "cannot walk", "infection", "rapidly worsening",
        )
        if (
            self.urgency in {"urgent", "emergency"}
            and any(term in text for term in age_terms)
            and not any(term in text for term in red_flag_terms)
        ):
            raise ValueError("Age alone does not make joint pain an urgent or emergency presentation")
        if self.urgency == "urgent" and ("fever" in text or "systemic illness" in text):
            if not any(link in text for link in (" with ", " and ", "alongside", "accompanied by")):
                raise ValueError("Connect fever or systemic illness to the relevant symptom or warning sign")
        if self.urgency == "urgent" and any(
            term in text for term in ("deformity", "unable to bear weight", "cannot walk", "after injury")
        ):
            raise ValueError("Severe injury, deformity, or inability to bear weight requires emergency-level triage")
        return self


class OverviewContent(BaseModel):
    topic_type: Literal["symptom", "diagnosis_or_condition", "general_health_topic"]
    explanation: str = Field(description="Brief explanation; do not present a symptom as a diagnosis")


class MedicalAnswer(BaseModel):
    overview: OverviewContent = Field(description="Explain the topic and identify whether it is a symptom or a diagnosis")
    subtypes_of_ailments: list[SymptomSubtype] = Field(
        max_length=5, description="Symptom-pattern categories only; put disease names under Causes, or return an empty list"
    )
    causes: list[PotentialCause] = Field(max_length=4, description="Potential causes, classified by type")
    symptoms: list[str] = Field(max_length=4, description="Common symptoms and relevant variation")
    complications: list[Complication] = Field(
        max_length=4, description="Consequences of an underlying condition only; do not list causes or diagnoses as complications"
    )
    home_remedies: list[HomeRemedy] = Field(
        max_length=3, description="Practical self-care measures, including safe use and evidence limits"
    )
    medicines_in_india: MedicinesInIndia = Field(
        description="OTC, herbal, and Ayurvedic options; do not invent local availability or doses"
    )
    contraindications: list[MedicinePrecaution] = Field(
        max_length=6, description="Specific medicine- or remedy-linked contraindications and precautions"
    )
    when_to_see_a_doctor: list[CareRecommendation] = Field(
        max_length=5, description="Care-seeking guidance grouped by urgency and timeframe"
    )
    evidence_review: Literal["not_independently_verified"] = Field(
        default="not_independently_verified",
        description="The pipeline has no source retrieval step, so model-generated evidence claims are not independently verified",
    )

    @model_validator(mode="after")
    def keep_causes_out_of_complications(self) -> "MedicalAnswer":
        causes = {cause.name.strip().casefold() for cause in self.causes}
        for complication in self.complications:
            if complication.outcome.strip().casefold() in causes:
                raise ValueError("A condition listed under Causes cannot be repeated as a Complication")
        return self


class OverviewSection(BaseModel):
    overview: OverviewContent = Field(description="Brief explanation and topic classification")


class SubtypesSection(BaseModel):
    subtypes_of_ailments: list[SymptomSubtype] = Field(
        max_length=5, description="Symptom-pattern categories only, never diseases that cause the symptom"
    )


class CausesSection(BaseModel):
    causes: list[PotentialCause] = Field(max_length=4, description="Potential causes, classified by type")


class SymptomsSection(BaseModel):
    symptoms: list[str] = Field(max_length=4, description="Common symptoms and relevant variation")


class ComplicationsSection(BaseModel):
    complications: list[Complication] = Field(
        max_length=4, description="Consequences only; name the underlying condition or circumstance they depend on"
    )


class HomeRemediesSection(BaseModel):
    home_remedies: list[HomeRemedy] = Field(
        max_length=3, description="Safe self-care measures and their evidence limits"
    )


class MedicinesSection(BaseModel):
    medicines_in_india: MedicinesInIndia = Field(
        description="OTC, herbal, and Ayurvedic options, with evidence and safety limits"
    )


class ContraindicationsSection(BaseModel):
    contraindications: list[MedicinePrecaution] = Field(max_length=6, description="Product-specific precautions")


class WhenToSeeDoctorSection(BaseModel):
    when_to_see_a_doctor: list[CareRecommendation] = Field(
        max_length=5, description="Care-seeking indications grouped by urgency and timing"
    )


SECTION_AGENTS: list[tuple[str, type[BaseModel], str]] = [
    ("Overview Agent", OverviewSection, "Summarize what the condition or symptom means."),
    ("Subtypes Agent", SubtypesSection, "Classify the symptom pattern only (for example acute/chronic, one/multiple joints, or inflammatory/mechanical pattern). Never list diseases such as osteoarthritis or gout here; those belong under Causes. Return an empty list if there are no useful recognized patterns."),
    ("Causes Agent", CausesSection, "List likely causes and distinguish established causes from possibilities. Classify gout as an inflammatory/crystal joint condition, not as referred pain; distinguish joint infection from systemic infection-related aches."),
    ("Symptoms Agent", SymptomsSection, "List common symptoms and important patterns."),
    ("Complications Agent", ComplicationsSection, "Report consequences, such as loss of function, only when they can result from an underlying condition or prolonged symptoms. Never list a cause or disease itself as a complication. For a nonspecific symptom, return an empty list if no consequence can be stated conditionally."),
    ("Home Remedies Agent", HomeRemediesSection, "Give practical self-care, identify the specific condition it may help, include safe use, and rate evidence conservatively. Do not generalize condition-specific exercise or weight-management benefits to all joint pain. Avoid bed-rest advice: recommend reducing aggravating activity while maintaining comfortable movement when appropriate. Do not invent contraindications for heat/cold; select cautions only from the schema's list. If there is an application duration, put one maximum time in duration_minutes and no timing in safe_use. A hot/swollen joint or fever needs clinical assessment rather than home treatment alone."),
    ("India Medicines Agent", MedicinesSection, "Cover potential OTC, herbal, and Ayurvedic options separately. No India-specific source is supplied, so mark local availability not_verified and do not imply that an item is legally OTC or locally available. State when benefit is condition-specific. Do not present tradition or biological plausibility as proven benefit. Leave herbal/Ayurvedic categories empty unless you can clearly state the limited evidence and product-specific risks."),
    ("Contraindications Agent", ContraindicationsSection, "Tie every precaution to a named medicine, product, or class; never use a generic target such as 'Drug'. Distinguish a true contraindication from a caution or interaction. For NSAIDs, risks such as GI bleeding/ulcer, kidney or cardiovascular problems, pregnancy, and interactions with anticoagulants or other NSAIDs should be stated as product-specific precautions unless a reliable source establishes an absolute contraindication. Avoid duplicated advice and blanket cautions."),
    ("Doctor Visit Agent", WhenToSeeDoctorSection, "Use emergency for very severe pain after injury, deformity, or inability to walk/bear weight; urgent for a sudden severe hot/swollen joint or joint pain accompanied by fever/systemic illness; and routine for persistent (for example, over two weeks), worsening, recurring, or activity-limiting symptoms. A child with joint problems should receive medical assessment, but age alone is not urgent; older age alone is not urgent. Do not classify fever alone, fatigue, night sweats, or weight loss alone as urgent; say persistent or unexplained symptoms warrant medical assessment."),
]


COMMON_INSTRUCTIONS = (
    "You are an evidence-informed medical information assistant. Answer only your assigned section. "
    "Do not diagnose the user or assume personal details. Be clear about uncertainty and evidence limits. "
    "No medical references or India-specific formulary sources are supplied. Do not invent evidence, local availability, drug doses, or treatment claims; mark evidence as limited or unestablished when appropriate. "
    "For medicine safety, mention when a pharmacist or clinician should be consulted. "
    "Keep the answer concise and do not repeat other sections. Do not classify a disease that causes a symptom as a subtype or complication of that symptom."
)


def generate_answer(question: str, model_name: str) -> MedicalAnswer:
    """Run one Agno agent per section and combine their typed outputs."""
    section_data: dict[str, object] = {}
    for agent_name, output_schema, role in SECTION_AGENTS:
        agent = Agent(
            name=agent_name,
            model=Ollama(
                id=model_name,
                api_key=None,
                options={"num_predict": 8192},
            ),
            instructions=[COMMON_INSTRUCTIONS, role],
            output_schema=output_schema,
            markdown=False,
        )
        response = agent.run(f"Health topic or question: {question}")
        if not isinstance(response.content, output_schema):
            raise RuntimeError(
                f"{agent_name} did not return valid structured output: {response.content!r}"
            )
        section_data.update(response.content.model_dump())
    return MedicalAnswer.model_validate(section_data)


def render_answer(answer: MedicalAnswer) -> str:
    """Render the validated response using the requested section headings."""
    lines = [
        "## Overview",
        "",
        f"**Topic type:** {answer.overview.topic_type.replace('_', ' ')}",
        "",
        answer.overview.explanation,
        "",
        "## Subtypes of Ailments",
        "",
    ]
    lines.extend([
        f"- **{item.pattern.replace('_', ' ')}:** {item.description}"
        for item in answer.subtypes_of_ailments
    ] or ["- No recognized symptom-pattern subtypes apply."])

    lines.extend(["", "## Causes", ""])
    lines.extend([
        f"- **{item.name}** ({item.category.replace('_', ' ')}): {item.explanation}"
        for item in answer.causes
    ] or ["- No specific causes identified."])

    lines.extend(["", "## Symptoms", ""])
    lines.extend([f"- {item}" for item in answer.symptoms] or ["- No specific symptoms listed."])

    lines.extend(["", "## Complications", ""])
    lines.extend([
        f"- **{item.outcome}:** {item.explanation} Depends on: {item.depends_on}."
        for item in answer.complications
    ] or ["- No general complications apply; risks depend on the underlying cause."])

    lines.extend(["", "## Home Remedies", ""])
    for item in answer.home_remedies:
        duration_text = (
            f"{item.duration_minutes} minutes per application"
            if item.duration_minutes is not None
            else "not applicable"
        )
        lines.extend([
            f"### {item.remedy}",
            f"- Applies to: {item.applies_to}",
            f"- Possible benefit: {item.possible_benefit}",
            f"- Safe use: {item.safe_use}",
            f"- Maximum application time: {duration_text}",
            f"- Cautions: {' '.join(HOME_REMEDY_CAUTION_TEXT[caution] for caution in item.cautions) if item.cautions else 'No specific cautions listed.'}",
            f"- Evidence quality: {item.evidence_quality.replace('_', ' ')}",
            f"- Evidence limits: {item.evidence_limits}",
            "",
        ])
    if not answer.home_remedies:
        lines.append("No specific home remedies apply.")

    lines.extend(["## Medicines in India (OTC, Herbal, Ayurvedic)", ""])
    for heading, options in (
        ("OTC", answer.medicines_in_india.otc),
        ("Herbal", answer.medicines_in_india.herbal),
        ("Ayurvedic", answer.medicines_in_india.ayurvedic),
    ):
        if heading == "OTC":
            heading = "Potential OTC options (India availability unverified)"
        lines.extend([f"### {heading}", ""])
        for option in options:
            lines.extend([
                f"- **{option.name}:** {option.possible_role}",
                f"  - Route: {option.route.replace('_', ' ')}",
                f"  - Applies to: {option.applies_to}",
                f"  - Evidence quality: {option.evidence_quality.replace('_', ' ')}",
                f"  - India availability: {option.india_availability.replace('_', ' ')}",
            ])
            if option.safety_risks:
                for risk in option.safety_risks:
                    lines.append(
                        f"  - {risk.risk_type.title()}: {risk.risk} Action: {risk.action}"
                    )
            else:
                lines.append("  - No product-specific safety details were generated.")
        if not options:
            lines.append("- No specific options recommended.")
        lines.append("")

    lines.extend(["## Contraindications", ""])
    lines.extend([
        f"- **{item.medicine_or_remedy} ({item.risk_type}):** {item.precaution} {item.action}"
        for item in answer.contraindications
    ] or ["- No product-specific contraindications identified."])

    lines.extend(["", "## When to See a Doctor", ""])
    for item in answer.when_to_see_a_doctor:
        lines.append(
            f"- **{item.urgency.title()} — {item.signs_or_situation}:** {item.action_and_timing}"
        )
    if not answer.when_to_see_a_doctor:
        lines.append("- Seek care if symptoms are severe, persistent, worsening, or concerning.")
    elif not any(item.urgency == "routine" for item in answer.when_to_see_a_doctor):
        lines.append("- **Routine:** Arrange a clinician review if symptoms persist, worsen, recur, or interfere with daily activities.")
    lines.extend([
        "",
        "*Evidence quality and India-specific medicine availability were not independently verified by this pipeline.*",
    ])
    return "\n".join(lines).rstrip() + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Chat with a local Ollama model.")
    parser.add_argument("--model", default="medgemma1.5", help="Ollama model name")
    parser.add_argument("--output", "-o", help="Save the answer to this file instead of printing it")
    parser.add_argument("question", nargs="+", help="Question to answer")
    args = parser.parse_args()

    question = " ".join(args.question)
    try:
        structured_answer = generate_answer(question, args.model)
    except Exception as exc:
        print(f"Could not generate a validated answer: {exc}")
        raise SystemExit(1) from exc
    answer = render_answer(structured_answer)
    if args.output:
        Path(args.output).write_text(answer, encoding="utf-8")
    else:
        print(answer)


if __name__ == "__main__":
    main()
