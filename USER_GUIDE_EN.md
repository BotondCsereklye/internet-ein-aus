# User Guide

This guide explains how to use the prototype without deep technical knowledge. The application is a hackathon demo and not a finished product for real school operations.

## Goal Of The Application

The app shows how internet access could be controlled per classroom. A classroom has a subnet, a current internet state, and optional allow rules for specific websites.

## Login

Start the app locally and open:

```text
http://127.0.0.1:8000
```

For the demo, log in as a teacher:

```text
Username: teacher.demo
Password: TeacherDemo123!
```

The admin login uses the password from your local `.env`.

## Dashboard

After logging in, the dashboard shows the classrooms visible to your user.

For each classroom, you can see:

- room name
- subnet and VLAN
- current internet state
- source of the last change
- buttons for `Internet ein`, `Internet aus`, and `Details`

## Turning Internet On And Off

You can change the state of a room from the dashboard or the detail view.

- `Internet ein` allows internet access.
- `Internet aus` blocks internet access according to the prototype policy.

In dry-run mode, no real firewall is changed. The app only writes the desired state to local files under `var/`.

## Detail View

Use `Details` to open a single classroom.

There you can inspect:

- current state
- manual controls
- allow rules
- assigned templates
- schedule rules
- classroom data and teacher assignment

## Allow Rules

An allow rule keeps specific targets reachable even when a classroom is set to `Internet aus`.

There are two types:

- host, for example `example.org`
- URL prefix, for example `https://example.org/course/1`

Important: HTTPS path rules are technically difficult. Real path control would require a web filter with TLS interception. The prototype documents this, but it is not a finished production setup.

## Templates

Templates are reusable collections of allow rules. An admin can attach a template to multiple classrooms instead of entering the same websites repeatedly.

## Schedules

Schedules define automatic rules per weekday and time range. Example:

```text
Monday, 08:00 to 09:45: internet off
```

If no matching rule is active, the global default state applies.

## Audit

The audit page lists important changes. This helps understand who changed what and when.

## Account

Under `Mein Konto`, users can change their own password and log out cleanly.

## Limitations

- The prototype is built for learning and demonstration.
- Dry-run mode does not change real network infrastructure.
- The Linux files under `deploy/` are examples and must be reviewed before any real use.
- Legal and organizational questions around web filtering are not resolved.
