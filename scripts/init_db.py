from __future__ import annotations

import argparse

from sqlalchemy import select

from app.config import Settings, get_settings
from app.database import build_engine, build_session_factory
from app.enums import UserRole
from app.models import Classroom, User, WhitelistTemplate
from app.services.bootstrap import (
    create_all_tables,
    ensure_runtime_directories,
    initialize_database,
)
from app.services.operations import (
    add_template_entry,
    create_or_update_classroom,
    create_or_update_template,
    create_or_update_user,
)


def seed_demo_data(session, app_settings: Settings) -> None:
    admin = session.scalar(select(User).where(User.username == app_settings.bootstrap_admin_username.lower()))
    if not admin:
        raise RuntimeError("Bootstrap admin missing; initialize_database must run first")

    room_specs = [
        ("Zimmer A1", "Informatikraum Oberstufe", "192.168.10.0/24", 110),
        ("Zimmer A2", "Sekundarstufe Mathematik", "192.168.11.0/24", 111),
        ("Zimmer A3", "Sprachenraum", "192.168.12.0/24", 112),
        ("Zimmer B1", "Naturwissenschaften", "192.168.20.0/24", 120),
        ("Zimmer B2", "Musikraum", "192.168.21.0/24", 121),
        ("Zimmer C1", "Primarstufe West", "192.168.30.0/24", 130),
        ("Zimmer C2", "Primarstufe Ost", "192.168.31.0/24", 131),
    ]
    for name, description, subnet_cidr, vlan_id in room_specs:
        classroom = session.scalar(select(Classroom).where(Classroom.name == name))
        create_or_update_classroom(
            session,
            actor=admin,
            classroom=classroom,
            name=name,
            description=description,
            subnet_cidr=subnet_cidr,
            vlan_id=vlan_id,
            teacher_ids=[],
        )
    session.flush()

    demo_template = session.scalar(select(WhitelistTemplate).where(WhitelistTemplate.name == "Lernplattformen"))
    demo_template = create_or_update_template(
        session,
        actor=admin,
        template=demo_template,
        name="Lernplattformen",
        description="Beispielhafte zentrale Freigaben fuer Lern- und Testseiten.",
    )
    existing_template_targets = {entry.normalized_target for entry in demo_template.entries}
    for host in ("example.org", "www.wikipedia.org"):
        if host not in existing_template_targets:
            add_template_entry(session, template=demo_template, actor=admin, value=host, comment="Demo")

    assigned_classroom_ids = [classroom.id for classroom in session.scalars(select(Classroom).order_by(Classroom.name).limit(3)).all()]
    demo_teacher = session.scalar(select(User).where(User.username == "teacher.demo"))
    create_or_update_user(
        session,
        actor=admin,
        user=demo_teacher,
        username="teacher.demo",
        full_name="Demo Teacher",
        password="TeacherDemo123!",
        role=UserRole.TEACHER,
        can_manage_schedules=True,
        classroom_ids=assigned_classroom_ids,
        is_active=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Initialize database and optional demo data.")
    parser.add_argument("--with-demo-data", action="store_true", help="Create sample classrooms, template and teacher")
    args = parser.parse_args()

    settings = get_settings()
    ensure_runtime_directories(settings)
    engine = build_engine(settings.database_url)
    session_factory = build_session_factory(engine)
    create_all_tables(engine)

    with session_factory() as session:
        initialize_database(session, settings)
        if args.with_demo_data:
            seed_demo_data(session, settings)
        session.commit()

    print("Database initialized successfully.")
    if args.with_demo_data:
        print("Demo data created. Demo teacher: teacher.demo / TeacherDemo123!")


if __name__ == "__main__":
    main()
