"""Register all API blueprints."""


def register_blueprints(app):
    from app.routes import (
        admin,
        appointments,
        auth,
        departments,
        doctors,
        health,
        medical_records,
        patients,
        prescriptions,
    )

    for module in (
        health,
        auth,
        admin,
        departments,
        doctors,
        patients,
        appointments,
        medical_records,
        prescriptions,
    ):
        app.register_blueprint(module.bp)
