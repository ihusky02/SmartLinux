"""Built-in categorized emoji catalog with shortcodes and bilingual search keywords."""

from __future__ import annotations

from typing import List

from smartlinux.core.models import EmojiEntry

DEFAULT_EMOJIS: List[EmojiEntry] = [
    # Faces & Emotions
    EmojiEntry("😄", "Uśmiech", ":smile:", "Emocje", ["smile", "happy", "uśmiech", "radość"]),
    EmojiEntry("😊", "Rumieniec", ":blush:", "Emocje", ["blush", "warm", "miło"]),
    EmojiEntry("😂", "Śmiech do łez", ":joy:", "Emocje", ["laugh", "lol", "śmiech", "haha"]),
    EmojiEntry("🤣", "Tarzam się ze śmiechu", ":rofl:", "Emocje", ["rofl", "haha", "śmiech"]),
    EmojiEntry("😉", "Mrugnięcie", ":wink:", "Emocje", ["wink", "oczko"]),
    EmojiEntry("😍", "Zakochany", ":heart_eyes:", "Emocje", ["love", "miłość", "oczy"]),
    EmojiEntry("😘", "Buziak", ":kissing_heart:", "Emocje", ["kiss", "buziak", "całus"]),
    EmojiEntry("😎", "Luzak", ":sunglasses:", "Emocje", ["cool", "okulary", "luz"]),
    EmojiEntry("🤔", "Zamyślony", ":thinking:", "Emocje", ["think", "myślę", "hmm"]),
    EmojiEntry("😅", "Uśmiech z potem", ":sweat_smile:", "Emocje", ["sweat", "uff"]),
    EmojiEntry("😢", "Smutek", ":cry:", "Emocje", ["sad", "cry", "smutek", "łza"]),
    EmojiEntry("😮", "Zaskoczenie", ":open_mouth:", "Emocje", ["wow", "shock", "szok"]),
    EmojiEntry("😴", "Senny", ":sleeping:", "Emocje", ["sleep", "sen", "dobranoc"]),
    EmojiEntry("🥳", "Impreza", ":partying:", "Emocje", ["party", "świętowanie", "urodziny"]),
    EmojiEntry("🤗", "Uścisk", ":hug:", "Emocje", ["hug", "przytul"]),
    # Gestures & People
    EmojiEntry("👍", "Kciuk w górę", ":thumbsup:", "Gesty", ["ok", "like", "super", "tak"]),
    EmojiEntry("👎", "Kciuk w dół", ":thumbsdown:", "Gesty", ["no", "nie"]),
    EmojiEntry("👏", "Brawa", ":clap:", "Gesty", ["clap", "brawo"]),
    EmojiEntry("🙏", "Dziękuję / Proszę", ":pray:", "Gesty", ["thanks", "please", "dzięki", "proszę"]),
    EmojiEntry("👋", "Cześć", ":wave:", "Gesty", ["hello", "hi", "cześć", "hej"]),
    EmojiEntry("🤝", "Uścisk dłoni", ":handshake:", "Gesty", ["deal", "zgoda"]),
    EmojiEntry("👌", "Idealnie", ":ok_hand:", "Gesty", ["ok", "perfect", "super"]),
    EmojiEntry("✌️", "Pokój", ":v:", "Gesty", ["peace", "victory"]),
    EmojiEntry("💪", "Siła", ":muscle:", "Gesty", ["strong", "siła", "moc"]),
    # Hearts & Symbols
    EmojiEntry("❤️", "Czerwone serce", ":heart:", "Symbole", ["love", "serce", "kocham"]),
    EmojiEntry("🧡", "Brzoskwiniowe serce", ":orange_heart:", "Symbole", ["peach", "orange", "serce"]),
    EmojiEntry("💙", "Niebieskie serce", ":blue_heart:", "Symbole", ["blue", "serce"]),
    EmojiEntry("✨", "Iskierki", ":sparkles:", "Symbole", ["sparkle", "magic", "gwiazdki"]),
    EmojiEntry("🔥", "Ogień", ":fire:", "Symbole", ["fire", "hot", "sztos", "ogień"]),
    EmojiEntry("🎉", "Konfetti", ":tada:", "Symbole", ["party", "grats", "gratulacje"]),
    EmojiEntry("✅", "Gotowe", ":check:", "Symbole", ["done", "ok", "gotowe"]),
    EmojiEntry("⚡", "Błyskawica", ":zap:", "Symbole", ["fast", "battery", "energia"]),
    EmojiEntry("⭐", "Gwiazdka", ":star:", "Symbole", ["star", "gwiazda"]),
    # Tech, Travel & Nature
    EmojiEntry("🐧", "Pingwin Linux", ":penguin:", "Linux i Świat", ["linux", "ubuntu", "tux", "pingwin"]),
    EmojiEntry("📱", "Smartfon", ":phone:", "Linux i Świat", ["phone", "mobile", "telefon"]),
    EmojiEntry("💻", "Komputer", ":laptop:", "Linux i Świat", ["laptop", "pc", "komputer"]),
    EmojiEntry("🚀", "Rakieta", ":rocket:", "Linux i Świat", ["rocket", "launch", "start"]),
    EmojiEntry("📷", "Aparat / Zdjęcie", ":camera:", "Linux i Świat", ["photo", "mms", "zdjęcie"]),
    EmojiEntry("📞", "Słuchawka", ":telephone:", "Linux i Świat", ["call", "zadzwoń"]),
    EmojiEntry("☕", "Kawa", ":coffee:", "Linux i Świat", ["coffee", "kawa"]),
    EmojiEntry("🚗", "Samochód", ":car:", "Linux i Świat", ["car", "auto", "jadę"]),
    EmojiEntry("☀️", "Słońce", ":sunny:", "Linux i Świat", ["sun", "pogoda", "słońce"]),
    EmojiEntry("🌧️", "Deszcz", ":rain:", "Linux i Świat", ["rain", "deszcz"]),
    EmojiEntry("🍑", "Brzoskwinia", ":peach:", "Linux i Świat", ["peach", "brzoskwinia"]),
    EmojiEntry("🐶", "Piesek", ":dog:", "Linux i Świat", ["dog", "pies"]),
]
