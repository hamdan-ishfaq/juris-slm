"""A login role for the app that row-level security applies to, and policies on every table with organisation data.

The owner role (the one running this migration) keeps bypassing the policies, so migrations, the law ingest and the
benchmarks use it. The app logs in as juris_app. Its password is not set here: alembic/env.py sets it from
APP_DB_PASSWORD on every upgrade.

Revision ID: 024_app_role_rls
Revises: 023_ingest_claim
"""
from alembic import op

revision = "024_app_role_rls"
down_revision = "023_ingest_claim"
branch_labels = None
depends_on = None

APP_ROLE = "juris_app"

_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"
_OWN = f"org_id = {_ORG}"
_OWN_CHUNK = "metadata->>'org_id' = NULLIF(current_setting('app.org_id', true), '')"


def _parent(table: str, column: str) -> str:
    # The subquery runs under the parent's own policy, so it finds only the caller's rows.
    return f"EXISTS (SELECT 1 FROM {table} p WHERE p.id = {column})"


# table -> (rows it may see and change, extra condition on new rows)
_POLICIES: dict[str, tuple[str, str | None]] = {
    "organizations": (f"id = {_ORG}", None),
    "users": (_OWN, None),
    "refresh_tokens": (_parent("users", "user_id"), None),
    "matters": (_OWN, None),
    "matter_members": (_parent("matters", "matter_id"), _parent("users", "user_id")),
    "matter_documents": (_OWN, _parent("matters", "matter_id")),
    "document_versions": (_parent("matter_documents", "document_id"), None),
    "clause_annotations": (_parent("matter_documents", "document_id"), None),
    "document_descriptions": (_parent("matter_documents", "document_descriptions.document_id"), None),
    "graph_nodes": (_parent("matter_documents", "document_id"), None),
    "graph_edges": (
        f"{_parent('graph_nodes', 'source_node_id')} AND {_parent('graph_nodes', 'target_node_id')}",
        None,
    ),
    "audit_events": (_OWN, None),
    "chat_threads": (_OWN, None),
    "chat_messages": (_parent("chat_threads", "thread_id"), None),
    "answer_feedback": (
        _parent("users", "user_id"),
        f"(thread_id IS NULL OR {_parent('chat_threads', 'thread_id')})",
    ),
    "corpus_sources": (_OWN, None),
    "document_chunks": (_OWN_CHUNK, None),
}

# Shared rows, which belong to no organisation: readable by the app, writable only by the owner.
_SHARED_READ = {
    "corpus_sources": "org_id IS NULL",
    "document_chunks": "metadata->>'kind' = 'law' AND metadata->>'org_id' IS NULL",
}

# Only what the code does. Deletes that cascade from a parent need no grant.
_GRANTS = {
    "SELECT, INSERT, UPDATE": ("organizations", "users", "corpus_sources"),
    "SELECT, INSERT, UPDATE, DELETE": (
        "refresh_tokens", "matters", "matter_members", "matter_documents", "chat_threads", "document_chunks",
        "document_descriptions",
    ),
    "SELECT, INSERT, DELETE": ("graph_nodes", "graph_edges", "chat_messages", "answer_feedback"),
    "SELECT, INSERT": ("document_versions", "clause_annotations", "audit_events"),
    "SELECT": ("law_provisions", "law_references"),
}

# name(argument type) -> (return type, body). Each returns organisation ids only: no content, no credentials.
_FUNCTIONS = {
    "auth_org_for_user(uuid)": ("uuid", "SELECT org_id FROM public.users WHERE id = $1"),
    "auth_org_for_email(text)": ("uuid", "SELECT org_id FROM public.users WHERE email = $1"),
    "auth_org_for_refresh_token(text)": (
        "uuid",
        "SELECT u.org_id FROM public.refresh_tokens t JOIN public.users u ON u.id = t.user_id WHERE t.token_hash = $1",
    ),
    "org_id_for_slug(text)": ("uuid", "SELECT id FROM public.organizations WHERE slug = $1"),
    "ingest_document_org(uuid)": ("uuid", "SELECT org_id FROM public.matter_documents WHERE id = $1"),
    "corpus_source_org(uuid)": ("uuid", "SELECT org_id FROM public.corpus_sources WHERE id = $1"),
    # Organisations with a document the sweep may have to act on: no live lease, or waiting longer than $1 seconds.
    "ingest_orgs_with_work(integer)": (
        "SETOF uuid",
        """
        SELECT DISTINCT org_id FROM public.matter_documents
        WHERE (ingest_status = 'processing' AND (ingest_lease_until IS NULL OR ingest_lease_until < now()))
           OR (ingest_status = 'pending' AND COALESCE(ingest_queued_at, uploaded_at) < now() - make_interval(secs => $1))
        """,
    ),
}


def _backfill() -> None:
    """Give rows without an organisation one, or nobody could see them any more."""
    op.execute(
        """
        INSERT INTO organizations (id, name, slug)
        SELECT gen_random_uuid(), 'Default Organization', 'default-org'
        WHERE EXISTS (SELECT 1 FROM users WHERE org_id IS NULL)
          AND NOT EXISTS (SELECT 1 FROM organizations WHERE slug = 'default-org')
        """
    )
    op.execute("UPDATE users SET org_id = (SELECT id FROM organizations WHERE slug = 'default-org') WHERE org_id IS NULL")
    op.execute("UPDATE chat_threads t SET org_id = u.org_id FROM users u WHERE t.user_id = u.id AND t.org_id IS NULL")
    op.execute(
        """
        UPDATE document_chunks c
        SET metadata = COALESCE(c.metadata, '{}'::jsonb) || jsonb_build_object('org_id', d.org_id::text)
        FROM matter_documents d
        WHERE c.document_id = d.id AND c.metadata->>'org_id' IS NULL AND COALESCE(c.metadata->>'kind', '') != 'law'
        """
    )


def upgrade() -> None:
    _backfill()
    # Roles belong to the whole server, so another database may have created it already.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
                CREATE ROLE {APP_ROLE} LOGIN;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}' AND (rolsuper OR rolbypassrls)) THEN
                RAISE EXCEPTION '{APP_ROLE} must be NOSUPERUSER NOBYPASSRLS';
            END IF;
        END $$
        """
    )
    op.execute(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}")
    for rights, tables in _GRANTS.items():
        op.execute(f"GRANT {rights} ON {', '.join(tables)} TO {APP_ROLE}")
    op.execute(f"GRANT USAGE ON SEQUENCE document_chunks_id_seq TO {APP_ROLE}")

    for table, (own, new_rows) in _POLICIES.items():
        op.execute(f"DROP POLICY IF EXISTS {table}_org_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        # Not forced: the owner must bypass, also when it isn't a superuser, for the functions below and the ingest.
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        check = f"({own}) AND {new_rows}" if new_rows else own
        op.execute(f"CREATE POLICY {table}_org_isolation ON {table} USING ({own}) WITH CHECK ({check})")
    for table, shared in _SHARED_READ.items():
        op.execute(f"CREATE POLICY {table}_shared_read ON {table} FOR SELECT USING ({shared})")

    for signature, (returns, body) in _FUNCTIONS.items():
        op.execute(
            f"CREATE FUNCTION {signature} RETURNS {returns} LANGUAGE sql STABLE SECURITY DEFINER "
            f"SET search_path = pg_catalog, public, pg_temp AS $fn${body}$fn$"
        )
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO {APP_ROLE}")


def downgrade() -> None:
    """Back to the policies of 010. The role stays, without rights here, because other databases may use it."""
    for signature in _FUNCTIONS:
        op.execute(f"DROP FUNCTION {signature}")
    for table in _SHARED_READ:
        op.execute(f"DROP POLICY {table}_shared_read ON {table}")
    old = (
        "current_setting('app.bypass_rls', true) = 'on' OR (current_setting('app.org_id', true) <> '' "
        "AND org_id = current_setting('app.org_id', true)::uuid)"
    )
    forced = ("matters", "matter_documents", "audit_events", "chat_threads")
    for table in _POLICIES:
        op.execute(f"DROP POLICY {table}_org_isolation ON {table}")
        if table in forced:
            op.execute(f"CREATE POLICY {table}_org_isolation ON {table} USING ({old}) WITH CHECK ({old})")
            op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        else:
            op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {APP_ROLE}")
    op.execute(f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {APP_ROLE}")
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {APP_ROLE}")
