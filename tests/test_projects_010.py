"""(0.10) What a repository states across its files: an Ansible project's inventory (hosts in groups), its plays
(what runs where, only the roles that run a service or deploy an application), its templates and variables naming
another group (who reaches whom, and how), an application its tasks deploy, a script's ad-hoc commands; a
Kubernetes workload's environment (an address of another workload, a database's URI, a ConfigMap several workloads
take: only what each one's code reads). The servers and their groups go to the map's server category, a group named
like a part apart from it, the same host in two repositories one server."""

from __future__ import annotations




def units(files: dict[str, str]) -> list[dict]:
    return [{"ukey": p, "path": p, "kind": "file", "title": p, "text": t, "meta": {}} for p, t in files.items()]


def triples(found: dict) -> set[tuple[str, str, str]]:
    return {(f["subject"], f["verb"], f["obj"]) for fs in found.values() for f in fs}


def test_masked_secrets_stay_yaml(ctx):
    from supagent.knowledge.projects import _yaml

    assert _yaml("a:\n  password: ***\n  l: [x, ***]\n  m: {p: ***}\n") == {
        "a": {"password": "***", "l": ["x", "***"], "m": {"p": "***"}}}


def test_ansible_files_without_an_extension_are_read(ctx):
    from supagent.knowledge.docs import wanted_file

    for path in ("hosts", "inventory", "inventories/prod/hosts", "hosts.example", "inventory-staging",
                 "group_vars/all", "group_vars/webservers", "host_vars/db-1", "group_vars/all/vault"):
        assert wanted_file(path, "docs"), path
    for path in ("roles/x/files/secret", "bin/secret-token", ".env", "roles/x/files/server_ca"):
        assert not wanted_file(path, "code"), path
    for path in ("bin/run", "scripts/backup", "bin/clean-deps.sh", "templates/app.conf.erb"):   # (0.10.10) scripts
        assert wanted_file(path, "code"), path


def test_the_secrets_of_configuration_are_masked_however_short(ctx):
    from supagent.knowledge.docs import mask_secrets

    for text, masked in [("upassword: abc", "upassword: ***"), ('auth_pass: "1ce24b6e"', "auth_pass: ***"),
                         ("mongo_admin_pass: 123456", "mongo_admin_pass: ***"),
                         ("#ansible_ssh_pass='pw-of-mine'  # a comment", "#ansible_ssh_pass=***  # a comment"),
                         ('-a "name=app host=% password=12345 priv=*.*:ALL"', '-a "name=app host=% password=*** '
                                                                              'priv=*.*:ALL"'),
                         ("app_secrets:\n  dev: 0f1e2d3c4b5a\n  prod: 9a8b7c6d5e4f\nother: 1",
                          "app_secrets:\n  dev: ***\n  prod: ***\nother: 1")]:
        assert mask_secrets(text)[0] == masked, text
    for kept in ("passenger_app_root: /opt/app", "ssl_key_file: site.p8", "password: str", "token = get_token()",
                 'db_password: ""', "bypass_cache: true", "secretName: tls", "password_min_length: 12",
                 "db = connect(host=h, password=PGPW)"):
        assert mask_secrets(kept)[0] == kept, kept


