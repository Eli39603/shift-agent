import core


def test_employee_identifier_validation(monkeypatch):
    staff = [{"employee_id": 101, "name": "Test Employee"}]
    monkeypatch.setattr(core, "employees", lambda: staff)

    for reference in (101, "101", " 101 "):
        employee, error = core.find_employee(reference)
        assert error is None
        assert employee["employee_id"] == 101

    employee, error = core.find_employee(999)
    assert employee is None
    assert "error" in error
