"""A second, unrelated podcast runs through every step with configuration only.

Nothing here looks like History of Philosophy: a different transcript layout, the generic
Whisper JSON adapter, metadata matched by file name, no corpus audit, episodes chosen by
season and number, and its own web app settings. The same offline fakes as in the HoP test
replace the models and Wikidata.
"""

import json

import pytest

from test_discovery import FakeEncoder
from test_ingestion import transcript
from test_update import REPOSITORY, loaders, quiet, web_data, write_steps
from spoken_record.build import update
from spoken_record.corpus import load_corpus, select_episodes
from spoken_record.ingestion import dump_json, read_jsonl
from spoken_record.validate import validate_build

SOURCE = "Podcasts/Longitude/whisper/season-2/ep07.json"


@pytest.fixture
def other_podcast(tmp_path):
    root = tmp_path
    (root / SOURCE).parent.mkdir(parents=True)
    (root / SOURCE).write_bytes(transcript(["Pāṇini studies free will and words. ",
                                            "He defends free will against his critics. "] * 6))
    dump_json(root / "profile.json", {"schema_version": 1, "adapter": "whisper_json",
                                      "transcripts_dir": "Podcasts/Longitude/whisper"})
    (root / "episodes.jsonl").write_text(json.dumps({
        "file": "season-2/ep07.json", "title": "Ep. 7 — Clocks at Sea", "date": "2022-05-17",
        "audio_url": "https://example.org/longitude/ep07.mp3", "page_url": "https://example.org/longitude/7",
        "facets": {"season": "Season 2"}}) + "\n")
    steps = write_steps(root)
    dump_json(root / "web.json", {"schema_version": 2, "site": {
        "archive_id": "longitude", "title": "Longitude", "subtitle": "a podcast about navigation",
        "series_facet": "season", "series_label": "Season", "episode_number_pattern": r"Ep\. (\d+) —",
        "entity_types": [{"type": "Person", "label": "Person", "plural": "people"},
                         {"type": "Concept", "label": "Idea", "plural": "ideas"}],
        "lifespan_type": None, "search_placeholder": "Search people and ideas…"}})
    dump_json(root / "corpus.json", {"schema_version": 1, "corpus_id": "longitude", "profile": "profile.json",
              "metadata": "episodes.jsonl", "episode_codes": {"series_field": "facets.season",
              "number_fields": ["title"], "number_pattern": r"Ep\. (\d+)", "path_field": "file",
              "path_in_transcripts_dir": True}, "steps": steps})
    return root


def test_episodes_of_another_podcast_are_chosen_by_season_and_number(other_podcast):
    config, setup = load_corpus(other_podcast, "corpus.json")
    [episode] = select_episodes(setup, config.episode_codes, "season 2 7")
    assert (episode.code, episode.source_path, episode.expected_sha256) == ("Season 2 7", SOURCE, None)


def test_second_podcast_runs_every_step_to_the_web_app(other_podcast):
    root = other_podcast
    update(root, "corpus.json", "Season 2 7", "longitude", loaders=loaders(), progress=quiet)
    data = {name: json.loads(value) for name, value in web_data(root, "longitude").items()}
    assert data["site.json"]["title"] == "Longitude" and data["site.json"]["series_label"] == "Season"
    assert data["site.json"]["lifespan_type"] is None
    [episode] = data["episodes.json"]
    assert (episode["code"], episode["title"], episode["series"]) == ("Season 2 7", "Clocks at Sea", "Season 2")
    assert episode["audio_url"] == "https://example.org/longitude/ep07.mp3"
    assert data["summary.json"]["episodes"] == 1 and data["summary.json"]["relation_edges"] >= 1


def test_a_language_corrected_in_the_metadata_redoes_the_passages_and_what_follows(other_podcast):
    root = other_podcast
    meta = json.loads((root / "episodes.jsonl").read_text())
    (root / "episodes.jsonl").write_text(json.dumps({**meta, "language": "en"}) + "\n")
    update(root, "corpus.json", "Season 2 7", "english", loaders=loaders(), progress=quiet)
    calls = {}
    again = update(root, "corpus.json", "Season 2 7", "again", loaders=loaders(calls), progress=quiet)
    assert [row["redone"] for row in json.loads((again / "manifest.json").read_bytes())["episodes"]] == [[]]
    # The transcript is the same; only the metadata names another language. Sentences are split
    # only for English, so the passages differ, and so does everything computed from them.
    (root / "episodes.jsonl").write_text(json.dumps({**meta, "language": "de"}) + "\n")
    build = update(root, "corpus.json", "Season 2 7", "german", loaders=loaders(calls), progress=quiet)
    [row] = json.loads((build / "manifest.json").read_bytes())["episodes"]
    assert row["redone"] == ["source", "passages", "mentions", "sentences", "graph", "embeddings"]
    folder = root / row["folder"]
    passages = [json.loads(line) for line in (folder / "passages.jsonl").read_text().splitlines()]
    from spoken_record.passages import passage_fingerprint
    from spoken_record.passage_models import SegmentationConfig
    steps = load_corpus(root, "corpus.json")[0].steps
    config = SegmentationConfig.model_validate_json((root / steps.segment).read_bytes())
    assert {p["segmentation_fingerprint"] for p in passages} == {passage_fingerprint(config, "de")}


def test_folders_keyed_before_the_language_was_part_of_the_key_are_kept(other_podcast, monkeypatch):
    """Folders written before 2026-12-19 have passage keys without the language. When their
    passages were made for the language the episode has now, nothing is redone: the keys are
    rewritten, the files stay, and the older build can still check its folders."""
    from spoken_record import episodes
    from spoken_record.validate import validate_build
    root = other_podcast
    real = episodes.keys
    # The key formula before the change, and no sentences part, which did not exist yet either.
    monkeypatch.setattr(episodes, "keys", lambda root, corpus, setup, source, version, segmentation=None, language=None:
                        {k: v for k, v in real(root, corpus, setup, source, version).items() if k != "sentences"})
    first = update(root, "corpus.json", "Season 2 7", "first", loaders=loaders(), progress=quiet)
    monkeypatch.setattr(episodes, "keys", real)
    [row] = json.loads((first / "manifest.json").read_bytes())["episodes"]
    folder = root / row["folder"]
    before = json.loads((folder / "manifest.json").read_bytes())["parts"]
    files = {p.name: p.read_bytes() for p in folder.iterdir() if p.name != "manifest.json"}
    calls = {}
    second = update(root, "corpus.json", "Season 2 7", "second", loaders=loaders(calls), progress=quiet)
    [row] = json.loads((second / "manifest.json").read_bytes())["episodes"]
    assert row["redone"] == ["sentences"] and row["keys_adopted"] == ["passages", "mentions", "graph", "embeddings"]
    assert "gliner" not in calls and "passage_encoder" not in calls
    now = {p.name: p.read_bytes() for p in folder.iterdir() if p.name != "manifest.json"}
    assert {name: now[name] for name in files} == files and set(now) - set(files) == {
        "sentences.jsonl", "transcript_profile.json"}
    after = json.loads((folder / "manifest.json").read_bytes())["parts"]
    assert after["passages"]["key"] != before["passages"]["key"] and after["coreference"] == before["coreference"]
    report = validate_build(root, first)
    assert not report["skipped"], report["skipped"]
    assert any("graph" in check for check in report["checks"]), report["checks"]


# Other transcript formats, metadata and settings. Everything below is synthetic: the readers,
# the profile and the views are exercised on made-up text with the offline fakes, so these tests
# show that the steps run and say what they could not do, not how well they do on real podcasts.

LINES = [("Ada", "Pāṇini studies free will and words."), ("Ben", "He defends free will against his critics.")] * 6
CUES = [(i * 4.0, (i + 1) * 4.0, who, text) for i, (who, text) in enumerate(LINES)]


def stamp(seconds: float, comma: bool = False) -> str:
    minutes, rest = divmod(seconds, 60)
    text = f"00:{int(minutes):02}:{rest:06.3f}"
    return text.replace(".", ",") if comma else text


def as_webvtt(rows) -> bytes:
    return ("WEBVTT\n\n" + "\n\n".join(f"{stamp(a)} --> {stamp(b)}\n<v {who}>{text}" for a, b, who, text in rows) + "\n").encode()


def as_srt(rows) -> bytes:
    return ("\n\n".join(f"{i}\n{stamp(a, True)} --> {stamp(b, True)}\n{who}: {text}"
                        for i, (a, b, who, text) in enumerate(rows, 1)) + "\n").encode()


def as_podcast_json(rows) -> bytes:
    return json.dumps({"version": "1.0.0", "segments": [{"speaker": who, "startTime": a, "endTime": b, "body": text}
                                                        for a, b, who, text in rows]}, ensure_ascii=False).encode()


FORMATS = {"webvtt": ("ep01.vtt", as_webvtt, {}), "srt": ("ep01.srt", as_srt, {"speaker_prefix": True}),
           "podcast_json": ("ep01.json", as_podcast_json, {})}
EPISODE = {"file": "ep01.vtt", "title": "Ep. 1: Harbour Lights", "date": "2023-03-02",
           "audio_url": "https://example.org/harbour/1.mp3", "facets": {"season": "Season 1"}}


def podcast(root, corpus_id, adapter, files: dict, rows: list, profile=None, steps=None) -> str:
    """A podcast of its own in ``root``, next to any other: its transcripts, metadata, source
    profile and corpus file, with the step settings of write_steps. The source profile names the
    language of all its episodes (English) unless ``profile`` says otherwise."""
    folder = f"Podcasts/{corpus_id}"
    for name, data in files.items():
        (root / folder / name).parent.mkdir(parents=True, exist_ok=True)
        (root / folder / name).write_bytes(data)
    dump_json(root / f"{corpus_id}.profile.json", {"schema_version": 1, "adapter": adapter, "transcripts_dir": folder,
                                                   "language": "en", **(profile or {})})
    (root / f"{corpus_id}.episodes.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))
    web = (root / "web.json").read_bytes() if (root / "web.json").exists() else None
    base = write_steps(root)
    if web is not None:                      # another podcast's site settings stay as they were
        (root / "web.json").write_bytes(web)
    dump_json(root / f"{corpus_id}.web.json", {"schema_version": 2, "site": {"archive_id": corpus_id, "title": corpus_id.title()}})
    dump_json(root / f"{corpus_id}.json", {"schema_version": 1, "corpus_id": corpus_id, "profile": f"{corpus_id}.profile.json",
              "metadata": f"{corpus_id}.episodes.jsonl", "episode_codes": {"series_field": "facets.season",
              "number_fields": ["title"], "number_pattern": r"Ep\. (\d+)", "path_field": "file",
              "path_in_transcripts_dir": True}, "steps": {**base, "web": f"{corpus_id}.web.json", **(steps or {})}})
    return f"{corpus_id}.json"


def episode_folder(root, build):
    [row] = json.loads((build / "manifest.json").read_bytes())["episodes"]
    return root / row["folder"]


def app_data(root, build_id) -> dict:
    """Every app data file, read as strict JSON (a NaN or an infinity fails)."""
    def refuse(value):
        raise ValueError(f"not strict JSON: {value}")
    folder = root / "export" / f"{build_id}-web/data"
    return {path.name: json.loads(path.read_text(), parse_constant=refuse) for path in sorted(folder.glob("*.json"))}


@pytest.mark.parametrize("kind", FORMATS)
def test_a_podcast_in_a_timed_text_format_keeps_its_speakers_apart_from_the_people_it_names(tmp_path, kind):
    name, write, profile = FORMATS[kind]
    corpus = podcast(tmp_path, "harbour", kind, {name: write(CUES)}, [{**EPISODE, "file": name}], profile)
    build = update(tmp_path, corpus, "all", "harbour", loaders=loaders(), progress=quiet)
    folder = episode_folder(tmp_path, build)
    assert folder.parent == tmp_path / "data/episodes/harbour"
    # The speakers are read into the segments, never into the text the models read.
    text = json.loads((folder / "transcript.json").read_bytes())["text"]
    assert "Ada" not in text and "Ben" not in text and text.startswith("Pāṇini studies free will and words.")
    sentences = read_jsonl(folder / "sentences.jsonl")
    assert [s["speakers"] for s in sentences] == [[who] for who, _ in LINES]
    assert [s["turn"] for s in sentences] == list(range(len(LINES)))
    assert [(s["start_s"], s["end_s"]) for s in sentences] == [(a, b) for a, b, *_ in CUES]
    report = json.loads((build / "transcript_profile.json").read_bytes())
    assert report["labelled_segments_share"] == 1.0 and report["timed_text_share"] == 1.0
    # Twelve sentences are too few to tell whether the capitals can be trusted, and the build says so.
    assert report["per_episode"][0]["capitalisation"]["reliable"] is None
    assert [w["code"] for w in report["warnings"]] == ["capitalisation"]
    labels = {e["label"] for e in app_data(tmp_path, "harbour")["entities.json"]}
    assert "Pāṇini" in labels and not {"Ada", "Ben"} & labels
    assert validate_build(tmp_path, build)["skipped"] == []


def test_a_podcast_whose_language_nobody_gives_is_not_split_into_sentences_and_says_so(tmp_path):
    corpus = podcast(tmp_path, "harbour", "webvtt", {"ep01.vtt": as_webvtt(CUES)}, [EPISODE], {"language": None})
    build = update(tmp_path, corpus, "all", "harbour", loaders=loaders(), progress=quiet)
    report = json.loads((build / "transcript_profile.json").read_bytes())
    [episode] = report["per_episode"]
    assert episode["language"] == {"source": "und", "processing": "und", "status": "undetermined"}
    assert episode["segmentation"]["sentences"] == 0 and episode["segmentation"]["methods"] == {"token_fallback": 5}
    assert {w["code"] for w in report["warnings"]} == {"language", "sentence_coverage", "capitalisation"}
    assert read_jsonl(episode_folder(tmp_path, build) / "sentences.jsonl") == []
    assert validate_build(tmp_path, build)["skipped"] == []


def test_a_name_prefix_in_subtitles_is_text_unless_the_profile_says_it_names_the_speaker(tmp_path):
    corpus = podcast(tmp_path, "harbour", "srt", {"ep01.srt": as_srt(CUES)}, [{**EPISODE, "file": "ep01.srt"}])
    build = update(tmp_path, corpus, "all", "harbour", loaders=loaders(), progress=quiet)
    folder = episode_folder(tmp_path, build)
    assert json.loads((folder / "transcript.json").read_bytes())["text"].startswith("Ada: Pāṇini studies")
    assert all(s["speakers"] == [None] for s in read_jsonl(folder / "sentences.jsonl"))
    assert json.loads((build / "transcript_profile.json").read_bytes())["labelled_segments_share"] == 0.0


def test_a_plain_text_podcast_without_dates_audio_series_or_times_is_built(tmp_path):
    text = "".join(f"{line}\n\n" if i % 4 == 3 else f"{line} " for i, (_, line) in enumerate(LINES)).encode()
    corpus = podcast(tmp_path, "harbour", "text", {"ep01.txt": text}, [{"file": "ep01.txt", "title": "Ep. 1: Harbour Lights"}])
    build = update(tmp_path, corpus, "all", "harbour", loaders=loaders(), progress=quiet)
    data = app_data(tmp_path, "harbour")
    [episode] = data["episodes.json"]
    assert episode["date"] is None and episode["audio_url"] is None and episode["series"] is None
    assert data["passages.json"] and all(p["start_s"] is None for p in data["passages.json"])
    features = data["capabilities.json"]["features"]
    assert features["audio"] == {"available": False, "count": 0, "of": 1}
    assert features["timestamps"] == {"available": False, "count": 0, "of": len(data["passages.json"])}
    report = json.loads((build / "transcript_profile.json").read_bytes())
    assert report["timed_text_share"] == 0.0 and report["untimed"] == [episode["id"]]
    assert all(s["start_s"] is None and s["timing_precision"] == "unavailable"
               for s in read_jsonl(episode_folder(tmp_path, build) / "sentences.jsonl"))
    assert validate_build(tmp_path, build)["skipped"] == []


def test_a_regional_language_tag_changes_only_what_reports_the_language(other_podcast):
    root = other_podcast
    meta = json.loads((root / "episodes.jsonl").read_text())
    (root / "episodes.jsonl").write_text(json.dumps({**meta, "language": "en"}) + "\n")
    first = update(root, "corpus.json", "Season 2 7", "english", loaders=loaders(), progress=quiet)
    (root / "episodes.jsonl").write_text(json.dumps({**meta, "language": "en-GB"}) + "\n")
    build = update(root, "corpus.json", "Season 2 7", "british", loaders=loaders(), progress=quiet)
    [row] = json.loads((build / "manifest.json").read_bytes())["episodes"]
    # The episode record keeps "en-GB"; the passages, mentions and graph are processed as "en".
    assert row["redone"] == ["source", "sentences"]
    report = json.loads((build / "transcript_profile.json").read_bytes())
    assert report["languages"] == {"en-GB -> en": 1}
    assert report["language_normalised"] == [report["per_episode"][0]["episode_id"]]
    assert "language" not in {w["code"] for w in report["warnings"]}
    def processed(folder):
        graph = json.loads((folder / "graph.json").read_bytes())
        return {key: graph[key] for key in ("passages", "nodes", "relations", "co_occurrence", "related")}
    assert processed(first) == processed(build)


def test_a_lowercase_podcast_without_punctuation_is_built_and_says_what_it_could_not_do(other_podcast):
    root = other_podcast
    # Lowercase and without punctuation, the names still capitalised, as some transcription tools write.
    words = ["i think Pāṇini studies free will and words ", "i say he defends free will against his critics "] * 6
    (root / SOURCE).write_bytes(transcript(words))
    build = update(root, "corpus.json", "Season 2 7", "lowercase", loaders=loaders(), progress=quiet)
    report = json.loads((build / "transcript_profile.json").read_bytes())
    [episode] = report["per_episode"]
    assert episode["capitalisation"]["reliable"] is False and episode["capitalisation"]["pronoun_i_capitalised_share"] == 0
    assert episode["segmentation"]["sentences"] == 0 and episode["punctuation"]["sentence_final_marks"] == 0
    assert {w["code"] for w in report["warnings"]} == {"sentence_coverage", "capitalisation"}
    manifest = json.loads((build / "manifest.json").read_bytes())
    assert manifest["transcript_warnings"] == {"sentence_coverage": 1, "capitalisation": 1}
    # Without sentence boundaries no "discussed together" pair has a sentence distance: a pair can
    # still be "repeated", never close, adjacent or weak, and the capability manifest says how many.
    contextual = app_data(root, "lowercase")["capabilities.json"]["features"]["contextual"]
    assert contextual["basis"] == "sentence_gaps" and contextual["pairs"] > 0
    assert contextual["without_gaps"] == contextual["pairs"]
    assert validate_build(root, build)["skipped"] == []


def test_two_podcasts_in_one_workspace_keep_their_episodes_apart(other_podcast):
    root = other_podcast
    first = update(root, "corpus.json", "Season 2 7", "longitude", loaders=loaders(), progress=quiet)
    corpus = podcast(root, "harbour", "webvtt", {"ep01.vtt": as_webvtt(CUES)}, [EPISODE])
    second = update(root, corpus, "all", "harbour", loaders=loaders(), progress=quiet)
    assert episode_folder(root, first).parent.name == "longitude" and episode_folder(root, second).parent.name == "harbour"
    longitude, harbour = app_data(root, "longitude"), app_data(root, "harbour")
    assert longitude["site.json"]["title"] == "Longitude" and harbour["site.json"]["title"] == "Harbour"
    for data in (longitude, harbour):
        ids = {e["id"] for e in data["episodes.json"]}
        assert len(ids) == 1 and {p["episode_id"] for p in data["passages.json"]} == ids
    assert not {e["id"] for e in longitude["episodes.json"]} & {e["id"] for e in harbour["episodes.json"]}
    assert validate_build(root, first)["skipped"] == [] and validate_build(root, second)["skipped"] == []


def test_views_search_and_filters_on_a_one_episode_podcast_say_what_they_cannot_show(tmp_path):
    root = tmp_path
    dump_json(root / "harbour.views.json", {"schema_version": 1,
              "areas": {"taxonomy": "a test taxonomy of navigation", "areas": [
                  {"key": "sky", "label": "Sky", "terms": ["star", "sun", "moon"]},
                  {"key": "sea", "label": "Sea", "terms": ["tide", "current", "wave"]}]},
              "history": {"periods": [{"key": "sail", "label": "Age of sail", "start": 1500, "end": 1850},
                                      {"key": "steam", "label": "Age of steam", "start": 1850, "end": 2000}]}})
    # HoP's search settings, with the dimension of the fake encoder's vectors.
    search = json.loads((REPOSITORY / "config/search.minilm-v1.json").read_bytes())
    dump_json(root / "harbour.search.json", {**search, "dimension": 768})
    dump_json(root / "harbour.filters.json", {"schema_version": 1})
    corpus = podcast(root, "harbour", "webvtt", {"ep01.vtt": as_webvtt(CUES)}, [EPISODE],
                     steps={"views": "harbour.views.json", "search": "harbour.search.json", "filters": "harbour.filters.json"})
    build = update(root, corpus, "all", "harbour", loaders={**loaders(), "search_encoder": FakeEncoder}, progress=quiet)
    data = app_data(root, "harbour")
    capabilities = data["capabilities.json"]
    assert capabilities["features"]["search"] == {"available": True} and "search.json" in data
    assert capabilities["views"]["atlas"] == {"available": False, "reason": data["atlas.json"]["unavailable"]["reason"]}
    assert "too few concepts for a map" in capabilities["views"]["atlas"]["reason"]
    for view, status in capabilities["views"].items():
        assert status["available"] or status["reason"]
    # The contract names no subject this podcast's settings do not give.
    assert data["fingerprints.json"]["contract"]["describes"].startswith("the areas a thinker")
    report = validate_build(root, build)
    assert set(report["skipped"]) == {"the views use model vectors, only their hashes are checked",
                                      "search.json holds model vectors, only its hash is checked"}
    assert "capability manifest redone from the app data" in report["checks"]


def test_an_archive_names_the_views_in_its_own_terms_or_keeps_the_apps_names():
    from spoken_record.web_export import site_row
    from spoken_record.web_models import SiteConfig
    assert "view_labels" not in site_row(SiteConfig(), set())
    named = site_row(SiteConfig(view_labels={"table": "Guests' Table", "atlas": "Map"}), set())
    assert named["view_labels"] == {"atlas": "Map", "table": "Guests' Table"}
    with pytest.raises(ValueError):
        SiteConfig(view_labels={"timeline": "Time"})
