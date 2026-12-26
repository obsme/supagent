"""(0.10.4) The learning's second round (a held-out corpus, then development material): a subject comes before its
verb and is the part right before it when there is one, a misspelled part is still that part, a common word in
another repository's file is a word, a noun is no verb ("a POST call to", "the bootstrap checks"), alternatives are
no fact, a queue drawn as the start of an arrow is read from; public addresses, license and reference addresses,
${X_HOST} placeholders; Monit's checks, Caddy's upstreams, the Beats' targets; Compose folders mounted or shared,
an extension's file; an Ansible role's services, the databases it makes accounts in, the web site it publishes."""
from __future__ import annotations



def test_a_roles_files_and_a_caddyfile_are_read(ctx):
    from supagent.knowledge.docs import wanted_file

    assert wanted_file("roles/monitoring/files/etc_monit_conf.d_postfix", "code")
    assert not wanted_file("roles/x/files/etc_ssl_private_server_key", "code") and not wanted_file("roles/x/files/secret", "code")
    assert wanted_file("caddy/Caddyfile", "code")
    assert not wanted_file("roles/monitoring/files/etc_monit_conf.d_postfix", "docs")
