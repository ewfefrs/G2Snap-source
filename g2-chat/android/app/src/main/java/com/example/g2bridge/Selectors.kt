package com.example.g2bridge

/**
 * Стартовые догадки о подписях UI ChatGPT (en + ru). Все совпадения — полные, без учёта регистра.
 * Только здесь живут строковые селекторы.
 */
object Selectors {
    private fun rx(vararg p: String): List<Regex> = p.map { Regex(it, RegexOption.IGNORE_CASE) }

    // TODO: подтвердить снимком с телефона
    val sendLabels: List<Regex> = rx("send", "send message", "send prompt", "отправить", "отправить сообщение")

    // TODO: подтвердить снимком с телефона
    val stopLabels: List<Regex> = rx("stop", "stop generating", "stop streaming", "остановить")

    // TODO: подтвердить снимком с телефона
    val newChatLabels: List<Regex> = rx("new chat", "новый чат")

    // TODO: подтвердить снимком с телефона
    val composerHints: List<Regex> = rx("message", "ask anything", "сообщение", "спросите что-нибудь", "спросить")

    // TODO: подтвердить снимком с телефона
    val voiceLabels: List<Regex> = rx("voice", "dictate", "голос", "диктовка", "start voice.*", "voice mode", "голосовой режим")

    // TODO: подтвердить снимком с телефона
    val actionLabels: List<Regex> = rx(
        "copy", "копировать", "regenerate", "повторить", "like", "dislike", "good response", "bad response",
        "read aloud", "прочитать вслух", "share", "поделиться", "more actions", "switch model"
    )
}
