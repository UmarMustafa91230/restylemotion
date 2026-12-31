"""Only real-looking e-mail addresses may sign up or log in."""
import json

import pytest
from fastapi.testclient import TestClient

import main
from emails import INVALID_EMAIL, is_valid_email

BAD = ["", "   ", "abubakar", "12345", "name@", "@gmail.com", "name@gmail", "name gmail.com", "a b@gmail.com",
       "a@@gmail.com", "name@gmail..com", ".name@gmail.com", "name.@gmail.com", "na..me@gmail.com",
       "name@-gmail.com", "name@gmail.c", "name@gmail.123", "name@.com", "name@gmail.com.", "name,x@gmail.com"]
GOOD = ["name@gmail.com", "  Name.Surname@Gmail.com ", "fa22-bse-001@cuiatd.edu.pk", "a+test@sub.example.co.uk",
        "x_1@example.io"]


@pytest.fixture()
def client(tmp_path, monkeypatch):
    f = tmp_path / "users.json"
    f.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(main, "USERS_FILE", f)
    return TestClient(main.app)


@pytest.mark.parametrize("email", BAD)
def test_bad_addresses_cannot_sign_up_or_log_in(client, email):
    assert not is_valid_email(email)
    for url, body in (("/auth/check-email", {}), ("/auth/register", {"name": "A", "password": "secret1"}),
                      ("/auth/login", {"password": "secret1"})):
        r = client.post(url, json={"email": email, **body})
        assert r.status_code == 400 and r.json()["detail"] == INVALID_EMAIL, url
    assert client.get("/auth/users").json() == []


@pytest.mark.parametrize("email", GOOD)
def test_good_addresses_work(client, email):
    assert client.post("/auth/check-email", json={"email": email}).status_code == 200
    assert client.post("/auth/register", json={"name": "A", "email": email, "password": "secret1"}).status_code == 200
    assert client.post("/auth/login", json={"email": email.upper(), "password": "secret1"}).status_code == 200
    assert client.post("/auth/login", json={"email": email, "password": "wrong"}).status_code == 401


def test_same_address_in_other_case_is_one_account(client):
    body = {"name": "A", "email": "name@gmail.com", "password": "secret1"}
    assert client.post("/auth/register", json=body).status_code == 200
    again = {**body, "email": "NAME@Gmail.com"}
    assert client.post("/auth/register", json=again).status_code == 400
    assert client.post("/auth/check-email", json={"email": again["email"]}).status_code == 400
    assert client.post("/auth/check-email", json={"email": "admin@restylemotion.com"}).status_code == 400


def test_account_saved_with_capitals_can_still_log_in(client):
    main.USERS_FILE.write_text(json.dumps([{"id": "u1", "name": "A", "email": "Old.User@Gmail.com", "role": "user",
                                            "password": main.hash_password("secret1"), "blocked": False}]))
    assert client.post("/auth/login", json={"email": "old.user@gmail.com", "password": "secret1"}).status_code == 200
