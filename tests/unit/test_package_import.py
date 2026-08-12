def test_application_package_can_be_imported() -> None:
    import app
    import app.main

    assert app is not None
