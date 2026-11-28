"""Locale validation and response-language instructions for chat turns."""

from __future__ import annotations

import re

LANGUAGE_TAG_RE = re.compile(r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")
LANGUAGE_NAMES = {
    "ar-SA": "Arabic (Saudi Arabia)",
    "de-DE": "German (Germany)",
    "en": "English",
    "en-GB": "English (United Kingdom)",
    "en-US": "English (United States)",
    "es-ES": "Spanish (Spain)",
    "es-MX": "Spanish (Mexico)",
    "fr-FR": "French (France)",
    "hi-IN": "Hindi (India)",
    "id-ID": "Indonesian (Indonesia)",
    "it-IT": "Italian (Italy)",
    "ja-JP": "Japanese",
    "ko-KR": "Korean",
    "nl-NL": "Dutch (Netherlands)",
    "pl-PL": "Polish (Poland)",
    "pt-BR": "Portuguese (Brazil)",
    "ru-RU": "Russian",
    "tr-TR": "Turkish (Turkey)",
    "zh-CN": "Mandarin Chinese (Simplified)",
}
NO_NOTES_ANSWER = "Nothing in your notes supports an answer, sir. I would rather admit the gap than invent a fact."
LOCALIZED_NO_NOTES_ANSWERS = {
    "ar-SA": "لا أجد في ملاحظاتك ما يدعم هذه الإجابة. أفضل توضيح ذلك بدلاً من اختلاق معلومة.",
    "de-DE": "Deine Notizen belegen diese Antwort nicht. Ich nenne lieber die Lücke, statt etwas zu erfinden.",
    "es-ES": "Tus notas no respaldan esa respuesta. Prefiero reconocerlo antes que inventar información.",
    "es-MX": "Tus notas no respaldan esa respuesta. Prefiero reconocerlo antes que inventar información.",
    "fr-FR": "Vos notes n'étayent pas cette réponse. Je préfère reconnaître cette limite plutôt que d'inventer.",
    "hi-IN": "आपके नोट्स इस जवाब का समर्थन नहीं करते। जानकारी गढ़ने के बजाय मैं इस कमी को स्पष्ट करूँगा।",
    "id-ID": "Catatan Anda tidak mendukung jawaban ini. Saya lebih baik mengakui kekurangannya daripada mengarang informasi.",
    "it-IT": "Le tue note non supportano questa risposta. Preferisco riconoscere il limite invece di inventare.",
    "ja-JP": "メモにはこの回答を裏付ける情報がありません。作り話をせず、その点をお伝えします。",
    "ko-KR": "메모에서 이 답변을 뒷받침하는 내용을 찾지 못했습니다. 지어내기보다 그 점을 말씀드리겠습니다.",
    "nl-NL": "Je notities ondersteunen dit antwoord niet. Ik benoem liever die leemte dan informatie te verzinnen.",
    "pl-PL": "Twoje notatki nie potwierdzają tej odpowiedzi. Wolę wskazać brak informacji, niż ją wymyślać.",
    "pt-BR": "Suas notas não sustentam essa resposta. Prefiro reconhecer essa lacuna a inventar informações.",
    "ru-RU": "В заметках нет подтверждения этому ответу. Лучше признать пробел, чем выдумывать сведения.",
    "tr-TR": "Notlarınız bu yanıtı desteklemiyor. Bilgi uydurmak yerine bu eksikliği belirtmeyi tercih ederim.",
    "zh-CN": "你的笔记没有依据支持这个回答。我会说明这一点，而不是编造信息。",
}


def normalize_language_tag(value: object) -> str:
    if not isinstance(value, str) or len(value) > 35:
        raise ValueError("language must be a valid BCP-47 locale tag")
    tag = value.strip().replace("_", "-")
    if not LANGUAGE_TAG_RE.fullmatch(tag):
        raise ValueError("language must be a valid BCP-47 locale tag")
    parts = tag.split("-")
    normalized = [parts[0].lower()]
    for part in parts[1:]:
        if len(part) == 4 and part.isalpha():
            normalized.append(part.title())
        elif len(part) in (2, 3) and part.isalpha():
            normalized.append(part.upper())
        else:
            normalized.append(part.lower())
    return "-".join(normalized)


def response_language_instruction(language: str) -> str:
    if language == "en-GB":
        return ""
    name = LANGUAGE_NAMES.get(language, language)
    if language == "en-US":
        return "Respond in English using United States spelling and conventions (en-US)."
    if language == "en":
        return "Respond in English."
    return (
        f"Respond in {name} (locale {language}). Preserve factual meaning, names, and source references. "
        "This preference does not change evidence, safety, privacy, or tool-use requirements."
    )


def system_prompt_for_language(base_prompt: str, language: str) -> str:
    instruction = response_language_instruction(language)
    return f"{base_prompt}\n\n{instruction}" if instruction else base_prompt


def no_notes_answer(language: str) -> str:
    return LOCALIZED_NO_NOTES_ANSWERS.get(language, NO_NOTES_ANSWER)
