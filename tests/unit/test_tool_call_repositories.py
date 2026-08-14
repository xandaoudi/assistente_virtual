from app.repositories.tool_calls import sanitize_tool_arguments, sanitize_tool_result


def test_reminder_audits_exclude_conversational_content_and_keep_operational_data() -> None:
    reminder_id = "bb77cff2-579f-4e1b-b16e-a1688c9c4cac"

    arguments = sanitize_tool_arguments(
        "create_reminder",
        {
            "title": "Ligar para João",
            "description": "Informação privada",
            "scheduled_at": "2026-08-20T08:00:00-03:00",
            "token": "secret",
        },
    )
    result = sanitize_tool_result(
        "create_reminder",
        {
            "status": "success",
            "result": {
                "data": {
                    "reminder_id": reminder_id,
                    "title": "Ligar para João",
                    "scheduled_at": "2026-08-20T08:00:00-03:00",
                    "status": "pending",
                }
            },
        },
    )

    assert arguments == {"scheduled_at": "2026-08-20T08:00:00-03:00"}
    assert result == {"status": "success", "result": {"data": {"reminder_id": reminder_id}}}


def test_reminder_listing_audit_retains_only_the_result_count() -> None:
    result = sanitize_tool_result(
        "list_reminders",
        {
            "status": "success",
            "result": {
                "data": {
                    "items": [
                        {"title": "Privado"},
                        {"title": "Também privado"},
                    ]
                }
            },
        },
    )

    assert result == {"status": "success", "result": {"data": {"item_count": 2}}}
