"""Social history from the record's social findings and questionnaire answers.

Fixed tables, no LLM. Three levels of privacy:
- plain facts go into their ``social_history`` field;
- *private* facts (stress, money worries, loneliness, moderate drinking) do too, but
  a guarded patient keeps them for tier D;
- *sensitive* facts (drugs, heavy drinking, abuse, jail, going without food) always go
  to tier D.
An answer that the tables do not know is cut, never copied raw.
"""

from shared import Sex

from patient_simulation.briefing.model import SocialHistory
from patient_simulation.briefing.sections import Context

TOBACCO = "Tobacco smoking status"
AUDIT_C = "Total score [AUDIT-C]"
DAST_10 = "Total score [DAST-10]"
HOUSING = "Housing status"
HOUSING_WORRY = "Are you worried about losing your housing [PRAPARE]"
HOUSEHOLD = "How many people are living or staying at this address [#]"
CONTACT = ("How often do you see or talk to people that you care about and feel close "
           "to [PRAPARE]")
UNMET_NEEDS = ("Have you or any family members you live with been unable to get any of "
               "the following when it was really needed in past 1 year [PRAPARE]")
INCOME = ("What was your best estimate of the total income of all family members from "
          "all sources, before taxes, in last year [PhenX]")
INSURANCE = "Primary insurance"
TRANSPORT = ("Has lack of transportation kept you from medical appointments, meetings, "
             "work, or from getting things needed for daily living")
STRESS_LEVEL = "Stress level"
PARTNER_FEAR = "Within the last year, have you been afraid of your partner or ex-partner"
SAFE_HOME = "Do you feel physically and emotionally safe where you currently live [PRAPARE]"
JAIL = ("Have you spent more than 2 nights in a row in a jail, prison, detention center, "
        "or juvenile correctional facility in past 1 year [PRAPARE]")
EDUCATION_SURVEY = "Highest level of education"

_TOBACCO = [  # (keyword in the answer, wording); first match wins
    ("never", "has never smoked"),
    ("ex-", "used to smoke, has quit"),
    ("former", "used to smoke, has quit"),
    ("daily", "smokes every day"),
    ("some day", "smokes now and then"),
    ("occasional", "smokes now and then"),
]
_EDUCATION = {
    "primary school": "left school after primary school",
    "high school": "finished high school",
    "higher education": "went to college or university",
    "less than high school degree": "did not finish high school",
    "high school diploma or ged": "finished high school",
    "more than high school": "went to college or university",
}
_MARITAL = {
    "married": "married",
    "never married": "single",
    "divorced": "divorced",
    "widowed": "widowed",
    "separated": "separated",
}
_STRESS = {
    "a little bit": "feels a little stressed lately",
    "somewhat": "feels somewhat stressed lately",
    "quite a bit": "feels quite stressed lately",
    "very much": "feels very stressed lately",
}
_INSURANCE = {
    "private insurance": "has private health insurance",
    "medicare": "insured through Medicare",
    "medicaid": "insured through Medicaid",
    "none": "has no health insurance",
    "no insurance": "has no health insurance",
    "uninsured": "has no health insurance",
}
_HEALTH_LITERACY = {
    "low": "knows little about health and the body",
    "medium": "an average understanding of health topics",
    "reads up online": "likes to look up health topics online",
}
_NO_ANSWER = {"", "no", "none", "i choose not to answer this question"}


def _number(text: str | None) -> float | None:
    try:
        return float(text) if text is not None else None
    except ValueError:
        return None


def social_history(ctx: Context) -> SocialHistory:
    case = ctx.case
    survey = {k: v.strip() for k, v in case.findings.survey.items()}
    social = set(case.findings.social)
    sh = SocialHistory()

    def private(topic: str, text: str | None) -> str | None:
        """Keep in the section, unless the patient is guarded: then tier D."""
        if text and ctx.guarded:
            ctx.hide(topic, text)
            return None
        return text

    # Substances
    answer = survey.get(TOBACCO, "").lower()
    sh.tobacco_use = next((w for key, w in _TOBACCO if key in answer), None)
    audit = _number(survey.get(AUDIT_C))
    if audit is not None:
        if audit == 0:
            sh.alcohol_use = "does not drink alcohol"
        elif audit <= 2:
            sh.alcohol_use = "drinks rarely, a glass now and then"
        elif audit <= 4:
            sh.alcohol_use = private("alcohol", "drinks a few times a week")
        else:
            ctx.hide("alcohol", "drinks most days, several drinks at a time"
                     if audit <= 7 else "drinks heavily, many drinks most days")
    dast = _number(survey.get(DAST_10))
    if dast is not None:
        if dast == 0:
            sh.drug_use = "has never used drugs"
        else:
            ctx.hide("drugs", "has used drugs now and then" if dast <= 2
                     else "uses drugs regularly")

    # Home and people
    housing = survey.get(HOUSING, "").lower()
    if housing == "i have housing":
        sh.home_type = "has a stable place to live"
    elif "do not have" in housing:
        ctx.hide("housing", "has no stable place to live right now")
    if "Housing unsatisfactory" in social:
        poor = private("housing", "the home is in poor condition")
        sh.home_type = "; ".join(t for t in (sh.home_type, poor) if t) or None
    household = _number(survey.get(HOUSEHOLD))
    marital = (case.profile.marital_status or "").lower()
    sh.relationship_status = _MARITAL.get(marital)
    if household is not None:
        n = int(household)
        if n <= 1:
            sh.lives_with = "lives alone"
        elif marital == "married":
            others = f" and {n - 2} other {'person' if n == 3 else 'people'}" if n > 2 else ""
            sh.lives_with = f"lives with their spouse{others}"
        else:
            sh.lives_with = f"lives with {n - 1} other {'person' if n == 2 else 'people'}"
    if {"Social isolation", "Limited social contact"} & social:
        sh.family_and_friends = private("friends and family",
                                        "rarely sees anyone; feels rather alone")
    elif contact := survey.get(CONTACT):
        sh.family_and_friends = f"sees or talks to people they feel close to {contact.lower()}"

    # Money and care
    income = _number(survey.get(INCOME))
    if income is not None:
        sh.financial.append(
            "money is very tight" if income < 25_000
            else "gets by, but money is sometimes tight" if income < 60_000
            else "gets by fine" if income < 120_000
            else "financially comfortable"
        )
    if survey.get(HOUSING_WORRY, "").lower() == "yes":
        sh.financial.append(private("money", "worried about losing the home") or "")
    unmet = survey.get(UNMET_NEEDS, "")
    if unmet.lower() not in _NO_ANSWER:
        ctx.hide("money", f"in the past year sometimes could not afford: {unmet.lower()}")
    insurance = _INSURANCE.get(survey.get(INSURANCE, "").lower())
    if insurance:
        sh.health_care_access_and_insurance.append(insurance)
    if survey.get(TRANSPORT, "").lower() == "yes":
        sh.health_care_access_and_insurance.append(
            private("getting to appointments",
                    "sometimes cannot get to appointments for lack of transport") or "")

    # Safety
    if "Victim of intimate partner abuse" in social:
        ctx.hide("safety at home", "has been hurt by their partner and is afraid of them")
    elif survey.get(PARTNER_FEAR, "").lower() == "yes":
        ctx.hide("safety at home", "has been afraid of their partner in the past year")
    elif survey.get(PARTNER_FEAR, "").lower() == "no":
        sh.safety_in_relationship = "feels safe with their partner"
    if survey.get(SAFE_HOME, "").lower() == "no":
        ctx.hide("safety at home", "does not feel safe at home")
    if "Reports of violence in the environment" in social:
        ctx.hide("safety at home", "there is violence in the neighbourhood")
    if "Has a criminal record" in social or survey.get(JAIL, "").lower() == "yes":
        ctx.hide("police or prison", "has a criminal record")

    # Person
    education = (case.profile.education or survey.get(EDUCATION_SURVEY) or "").lower()
    sh.education = _EDUCATION.get(education)
    if case.profile.occupation and case.profile.occupation != "unknown":
        sh.occupation = case.profile.occupation
    sh.health_literacy = _HEALTH_LITERACY[case.character.health_knowledge]
    if case.profile.sex != Sex.OTHER:
        sh.sex_assigned_at_birth = case.profile.sex.value

    # Daily life (invented by the profile LLM step, consistent with the record)
    life = case.profile.lifestyle
    ok = lambda t: t if ctx.guard.ok(t) else None  # noqa: E731
    sh.diet, sh.exercise, sh.sleep = ok(life.diet), ok(life.exercise), ok(life.sleep)
    sh.hobbies_and_interests = [h for h in life.hobbies if ctx.guard.ok(h)]

    level = _STRESS.get(survey.get(STRESS_LEVEL, "").lower())
    if level or "Stress" in social:
        stress = private("stress", level or "feels under a lot of stress lately")
        if stress:
            sh.stressors.append(stress)
    return sh
