from app.models import Department

from .conftest import login, make_user, student_payload


def test_public_lists_multi_university(client, academic):
    unis = client.get("/api/v1/universities").json["data"]
    assert {u["short_name"] for u in unis} == {"AU", "BI"}
    a = academic["a"]
    depts = client.get(f"/api/v1/departments?university_id={a['uni']}").json["data"]
    assert {d["name"] for d in depts} == {"Computer Science", "Business Administration"}
    progs = client.get(f"/api/v1/programmes?university_id={a['uni']}").json["data"]
    assert {(p["degree_level"], p["academic_structure"]) for p in progs} == {("bachelors", "semester"), ("masters", "year")}
    assert len(client.get(f"/api/v1/programmes?degree_level=masters").json["data"]) == 2
    assert len(client.get(f"/api/v1/campuses?university_id={a['uni']}").json["data"]) == 1


def test_only_super_admin_creates_university(client, academic):
    body = {"name": "Gamma University", "short_name": "GU", "country": "Pakistan"}
    assert client.post("/api/v1/universities", json=body).status_code == 401
    make_user("ua@example.com", "university_admin", university_id=academic["a"]["uni"])
    login(client, "ua@example.com")
    assert client.post("/api/v1/universities", json=body).status_code == 403
    client.post("/api/v1/auth/logout")
    make_user("sa@example.com", "super_admin")
    login(client, "sa@example.com")
    r = client.post("/api/v1/universities", json=body)
    assert r.status_code == 201
    assert client.post("/api/v1/universities", json=body).status_code == 409


def test_university_admin_is_scoped_to_own_university(client, academic):
    a, b = academic["a"], academic["b"]
    make_user("ua@example.com", "university_admin", university_id=a["uni"])
    login(client, "ua@example.com")
    ok = client.post("/api/v1/departments", json={"university_id": a["uni"], "name": "Physics", "discipline": "Sciences"})
    assert ok.status_code == 201
    assert client.post("/api/v1/departments", json={"university_id": b["uni"], "name": "Physics"}).status_code == 403
    assert client.patch(f"/api/v1/departments/{b['cs']}", json={"name": "Hacked"}).status_code == 403
    assert client.delete(f"/api/v1/departments/{b['cs']}").status_code == 403
    assert client.patch(f"/api/v1/departments/{a['cs']}", json={"name": "CS and IT"}).status_code == 200
    assert client.patch(f"/api/v1/departments/{a['cs']}", json={"university_id": b["uni"]}).status_code == 422
    # may not rename own university
    assert client.patch(f"/api/v1/universities/{a['uni']}", json={"name": "Renamed"}).status_code == 403
    assert client.patch(f"/api/v1/universities/{a['uni']}", json={"website": "https://alpha.example"}).status_code == 200
    assert client.patch(f"/api/v1/universities/{b['uni']}", json={"website": "https://x.example"}).status_code == 403


def test_programme_creation_and_deactivation_hidden_from_public(client, academic):
    a = academic["a"]
    make_user("ua@example.com", "university_admin", university_id=a["uni"])
    login(client, "ua@example.com")
    r = client.post("/api/v1/programmes", json={"department_id": a["cs"], "name": "PhD Computer Science",
                                                 "degree_level": "phd", "duration_years": 4, "academic_structure": "year"})
    assert r.status_code == 201
    assert client.post("/api/v1/programmes", json={"department_id": a["cs"], "name": "X", "degree_level": "wizard"}).status_code == 422
    pid = r.json["data"]["id"]
    assert client.patch(f"/api/v1/programmes/{pid}", json={"status": "inactive"}).status_code == 200
    client.post("/api/v1/auth/logout")
    names = [p["name"] for p in client.get(f"/api/v1/programmes?department_id={a['cs']}").json["data"]]
    assert "PhD Computer Science" not in names


def test_student_profile_read_update_and_completion(client, academic):
    a = academic["a"]
    client.post("/api/v1/auth/register", json=student_payload(a))
    prof = client.get("/api/v1/students/me").json["data"]
    assert prof["skills"] == ["Python"] and prof["completion"]["percent"] < 100
    assert "cgpa" in prof["completion"]["missing"]
    r = client.patch("/api/v1/students/me", json={"cgpa": 3.4, "career_goals": "ML engineer",
                                                  "preferred_categories": ["internship", "scholarship"],
                                                  "preferred_language": "ur"})
    assert r.status_code == 200 and r.json["data"]["cgpa"] == 3.4
    assert r.json["data"]["preferred_language"] == "ur"
    assert "cgpa" not in r.json["data"]["completion"]["missing"]
    assert client.patch("/api/v1/students/me", json={"cgpa": 9}).status_code == 422
    assert client.patch("/api/v1/students/me", json={"programme_id": a["mba"]}).status_code == 422  # wrong dept
    assert client.patch("/api/v1/students/me", json={"department_id": a["biz"], "programme_id": a["mba"],
                                                     "degree_level": "masters", "academic_year": 1}).status_code == 200


def test_skills_and_interests_add_and_remove(client, academic):
    client.post("/api/v1/auth/register", json=student_payload(academic["a"]))
    r = client.put("/api/v1/students/me/skills", json={"names": ["Python", "python", "SQL"]})
    assert r.json["data"]["skills"] == ["Python", "SQL"]  # case-insensitive dedupe
    assert client.put("/api/v1/students/me/skills", json={"names": ["SQL"]}).json["data"]["skills"] == ["SQL"]
    assert client.put("/api/v1/students/me/interests", json={"names": []}).json["data"]["interests"] == []
    assert client.put("/api/v1/students/me/skills", json={"names": [""]}).status_code == 422


def test_student_endpoints_forbidden_for_non_students(client, academic):
    make_user("sa@example.com", "super_admin")
    login(client, "sa@example.com")
    # super_admin passes role gate but has no profile -> 404, never another student's data
    assert client.get("/api/v1/students/me").status_code == 404
    client.post("/api/v1/auth/logout")
    make_user("org@example.com", "organization")
    login(client, "org@example.com")
    assert client.get("/api/v1/students/me").status_code == 403


def test_engine_input_matches_ai_engine_contract(client, academic):
    from app.models import StudentProfile
    from ai_engine.preprocessing.schemas import StudentInput
    client.post("/api/v1/auth/register", json=student_payload(academic["a"], cgpa=3.2))
    engine_in = StudentProfile.query.one().to_engine_input()
    parsed = StudentInput.model_validate(engine_in)
    assert str(parsed.university_id) == str(academic["a"]["uni"]) and "Python" in parsed.skills
