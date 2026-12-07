"""Validation and backward-compatible normalization of lyrics records."""
from ..data import SONG_FORMAT_VERSION


_LANGUAGE_ALIASES = {
    "zh": "zh", "cn": "zh", "chinese": "zh", "中文": "zh", "汉语": "zh",
    "ja": "ja", "jp": "ja", "japanese": "ja", "日本語": "ja", "日语": "ja", "日文": "ja",
    "en": "en", "英语": "en", "英文": "en", "english": "en",
    "ko": "ko", "kr": "ko", "韩语": "ko", "한국어": "ko", "korean": "ko",
}


def _language(value, label: str = "song.language") -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label}必须是非空字符串。")
    normalized_value = value.strip().lower()
    # Keep the format open to other languages alongside Japanese and English.
    return _LANGUAGE_ALIASES.get(normalized_value, normalized_value)


def _required_text(value, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label}必须是非空字符串。")
    return value.strip()


def _optional_text(value, label: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{label}必须是字符串。")
    return value.strip()


def validate_song_payload(payload: object) -> dict:
    """Validate the public JSON format and return the stored song record."""
    if not isinstance(payload, dict):
        raise ValueError("歌词文件必须是 JSON 对象。")
    if type(payload.get("version")) is not int or payload["version"] != SONG_FORMAT_VERSION:
        raise ValueError(f"只支持 version 为 {SONG_FORMAT_VERSION} 的歌词文件。")

    raw_song = payload.get("song")
    if not isinstance(raw_song, dict):
        raise ValueError("song 必须是对象。")
    song_id = _required_text(raw_song.get("id"), "song.id")
    title = _required_text(raw_song.get("title"), "song.title")
    artist = _optional_text(raw_song.get("artist", ""), "song.artist")
    cover = _optional_text(raw_song.get("cover", ""), "song.cover")
    # Old imports did not have a language field and are treated as Chinese.
    language = _language(raw_song.get("language", payload.get("language", "zh")))

    raw_lyrics = payload.get("lyrics")
    if not isinstance(raw_lyrics, list) or not raw_lyrics:
        raise ValueError("lyrics 必须是至少包含一行的数组。")
    lyrics = []
    lyric_ids = set()
    for index, line in enumerate(raw_lyrics, 1):
        if not isinstance(line, dict):
            raise ValueError(f"lyrics[{index}] 必须是对象。")
        line_id = _required_text(line.get("id"), f"lyrics[{index}].id")
        raw_text = line.get("text", line.get("original"))
        text = _required_text(raw_text, f"lyrics[{index}].text")
        line_language = _language(line.get("language", language), f"lyrics[{index}].language")
        if line_id in lyric_ids:
            raise ValueError(f"歌词行 ID 重复：{line_id}")
        lyric_ids.add(line_id)
        normalized_line = {"id": line_id}
        if "language" in line:
            normalized_line["language"] = line_language
        if line_language == "ja":
            romaji = line.get(
                "romaji",
                line.get("romanization", line.get("romanized", line.get("roman", ""))),
            )
            romaji = _required_text(romaji, f"lyrics[{index}].romaji")
            translation = _required_text(
                line.get("translation", ""), f"lyrics[{index}].translation"
            )
            normalized_line.update({"romaji": romaji, "text": text, "translation": translation})
        else:
            normalized_line["text"] = text
            if "translation" in line:
                normalized_line["translation"] = _optional_text(
                    line.get("translation"), f"lyrics[{index}].translation"
                )
        # Split points are a local learning preference. They are deliberately
        # ignored here so imported song JSON never owns this UI state.
        lyrics.append(normalized_line)

    raw_vocab = payload.get("vocab")
    if not isinstance(raw_vocab, list):
        raise ValueError("vocab 必须是数组。")
    vocab = []
    vocab_ids = set()
    surfaces = set()
    for index, word in enumerate(raw_vocab, 1):
        if not isinstance(word, dict):
            raise ValueError(f"vocab[{index}] 必须是对象。")
        word_id = _required_text(word.get("id"), f"vocab[{index}].id")
        surface = _required_text(word.get("surface"), f"vocab[{index}].surface")
        reading = _optional_text(word.get("reading", ""), f"vocab[{index}].reading")
        meaning = _required_text(word.get("meaning"), f"vocab[{index}].meaning")
        note = _optional_text(word.get("note", ""), f"vocab[{index}].note")
        if word_id in vocab_ids:
            raise ValueError(f"生词 ID 重复：{word_id}")
        if surface in surfaces:
            raise ValueError(f"生词原文重复：{surface}")
        vocab_ids.add(word_id)
        surfaces.add(surface)
        vocab.append({
            "id": word_id,
            "surface": surface,
            "reading": reading,
            "meaning": meaning,
            "note": note,
        })

    return {
        "id": song_id,
        "title": title,
        "artist": artist,
        "cover": cover,
        "language": language,
        "lyrics": lyrics,
        "vocab": vocab,
    }


def normalize_stored_song(record: object) -> dict | None:
    """Keep malformed old records out of the page without breaking startup."""
    if not isinstance(record, dict):
        return None
    payload = {
        "version": SONG_FORMAT_VERSION,
        "song": {
            "id": record.get("id"),
            "title": record.get("title"),
            "artist": record.get("artist", ""),
            "cover": record.get("cover", ""),
            "language": record.get("language", "zh"),
        },
        "lyrics": record.get("lyrics"),
        "vocab": record.get("vocab"),
    }
    try:
        return validate_song_payload(payload)
    except ValueError:
        return None


