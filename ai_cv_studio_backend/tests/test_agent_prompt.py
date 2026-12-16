from types import SimpleNamespace

from app.agent_prompt import (
    AGENT_SYSTEM_PROMPT,
    build_model_messages,
    clean_model_text,
    format_tool_error,
    format_tool_result,
    parse_tool_call,
    summarize_pending_action,
)


def test_system_prompt_matches_training():
    assert len(AGENT_SYSTEM_PROMPT) == 408
    assert AGENT_SYSTEM_PROMPT.startswith("Tu es l'agent d'AI CV Studio.")
    assert AGENT_SYSTEM_PROMPT.endswith("Ne fabrique aucun identifiant ni résultat.")


def test_clean_model_text_removes_special_tokens():
    assert clean_model_text("Bonjour<|im_end|><|endoftext|>") == "Bonjour"
    assert clean_model_text("  <|im_start|>Salut  ") == "Salut"


def test_parse_valid_tool_call():
    text = 'Je vais regarder.\n<tool_call>\n{"name": "get_candidate_profile", "arguments": {}}\n</tool_call>'
    found, call = parse_tool_call(text)
    assert found is True
    assert call == {"name": "get_candidate_profile", "arguments": {}}

    found, call = parse_tool_call(
        '<tool_call>{"name": "analyze_job_offer", "arguments": "{\\"offer_text\\": \\"x\\"}"}</tool_call>'
    )
    assert found is True
    assert call == {"name": "analyze_job_offer", "arguments": {"offer_text": "x"}}


def test_parse_absent_or_malformed_tool_call():
    assert parse_tool_call("Bonjour, comment allez-vous ?") == (False, None)
    found, call = parse_tool_call('<tool_call>{"name": "x", "arguments": {oops}</tool_call>')
    assert found is True
    assert call is None
    found, call = parse_tool_call("<tool_call>pas du json</tool_call>")
    assert found is True
    assert call is None
    found, call = parse_tool_call('<tool_call>{"arguments": {}}</tool_call>')
    assert found is True
    assert call is None


def test_build_model_messages_uses_training_format():
    history = [
        SimpleNamespace(role="user", content="Bonjour"),
        SimpleNamespace(role="assistant", content='<tool_call>{"name": "get_candidate_profile", "arguments": {}}</tool_call>'),
        SimpleNamespace(role="tool", content="Brouillon chargé."),
        SimpleNamespace(role="assistant", content="Voici votre CV."),
        SimpleNamespace(role="user", content="Merci"),
    ]
    messages = build_model_messages(history, max_messages=24)
    assert messages[0] == {"role": "system", "content": AGENT_SYSTEM_PROMPT}
    assert messages[1] == {"role": "user", "content": "Bonjour"}
    assert messages[2]["role"] == "assistant"
    assert messages[3] == {"role": "user", "content": "<tool_response>\nBrouillon chargé.\n</tool_response>"}
    assert messages[4] == {"role": "assistant", "content": "Voici votre CV."}
    assert messages[5] == {"role": "user", "content": "Merci"}


def test_build_model_messages_trims_and_starts_on_user():
    history = [
        SimpleNamespace(role="user", content="u1"),
        SimpleNamespace(role="assistant", content="a1"),
        SimpleNamespace(role="user", content="u2"),
        SimpleNamespace(role="assistant", content="a2"),
        SimpleNamespace(role="tool", content="r2"),
        SimpleNamespace(role="user", content="u3"),
    ]
    messages = build_model_messages(history, max_messages=2)
    assert [m["role"] for m in messages] == ["system", "user"]
    assert messages[1]["content"] == "u3"


def test_format_tool_result_key_tools():
    cv = {
        "target_role": "Développeur",
        "experiences": [{"id": "exp_1"}],
        "projects": [],
        "skills": [{"name": "Python"}],
        "education": [],
    }
    profile = format_tool_result("get_candidate_profile", {"cv": cv})
    assert profile.startswith("Brouillon chargé.")
    assert "Objectif professionnel : Développeur." in profile
    assert "Expériences : 1." in profile
    assert "Informations manquantes : formation." in profile

    assert format_tool_result(
        "add_cv_experience", {"experience_ref": "exp_42"}
    ) == "Expérience confirmée ajoutée. Référence backend : exp_42."
    assert format_tool_result(
        "preview_cv", {"preview_ref": "preview_abc"}
    ) == "Aperçu généré : preview_abc. Le PDF final n'a pas été exporté."
    assert format_tool_result(
        "export_cv_pdf", {"export_id": "export_9"}
    ) == (
        "Export PDF terminé. Référence : export_9. "
        "Le document correspond à la version prévisualisée et confirmée."
    )
    assert format_tool_result(
        "analyze_job_offer", {"job_analysis_ref": "job_1", "matched_known_keywords": ["react", "git"]}
    ) == "Analyse d'offre générée. Référence : job_1. Compétences citées : react, git."
    assert format_tool_result(
        "ask_experience_discovery_question", {"question": "Quelle tâche ?"}
    ) == "Quelle tâche ?"
    assert format_tool_result("remove_cv_experience", {}) == "Expérience supprimée du brouillon du CV."


def test_format_tool_error_variants():
    assert format_tool_error("Aperçu introuvable.") == "Erreur : Aperçu introuvable."
    list_error = format_tool_error([
        {"path": ["title"], "message": "champ requis"},
        {"path": [], "message": "invalide"},
    ])
    assert "title : champ requis" in list_error
    assert "invalide" in list_error
    dict_error = format_tool_error({"message": "CV invalide", "errors": [{"path": ["skills"], "message": "type"}]})
    assert "CV invalide" in dict_error
    assert "skills : type" in dict_error


def test_summarize_pending_action():
    summary = summarize_pending_action("add_cv_experience", {
        "title": "Stage en support informatique",
        "type": "internship",
        "context": "Service informatique",
        "period": "Juin à août 2025",
    })
    assert "Stage en support informatique" in summary
    assert "internship" in summary
    assert "Juin à août 2025" in summary

    export_summary = summarize_pending_action("export_cv_pdf", {
        "template_id": "classique", "preview_ref": "preview_1",
    })
    assert "Exporter le CV en PDF" in export_summary
    assert "preview_1" in export_summary
