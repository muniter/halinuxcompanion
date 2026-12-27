from halinuxcompanion.companion import Companion
import json


def base_config() -> dict:
    with open("tests/config.json") as f:
        return json.load(f)


def test_update_registration_carries_the_current_push_url():
    config = base_config()
    config["computer_ip"] = "192.168.1.174"
    config.setdefault("services", {})["notifications"] = {
        "enabled": True, "url_program": "xdg-open", "commands": {}}
    companion = Companion(config)

    payload = companion.update_registration_payload()

    assert payload["type"] == "update_registration"
    assert payload["data"]["app_data"]["push_url"].startswith("http://192.168.1.174:")


def test_update_registration_only_sends_fields_home_assistant_accepts():
    # update_registration rejects registration-only fields such as device_id.
    companion = Companion(base_config())

    data = companion.update_registration_payload()["data"]

    assert set(data) <= {
        "app_data", "app_version", "device_name", "manufacturer", "model", "os_version"}
