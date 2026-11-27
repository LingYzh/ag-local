"""Offline source/target verification for a staged SQLite promotion.

Call only while the caller holds the source and target lifecycle/DB locks.
This module does not activate or modify either database.
"""
from v5_server.business.h09_confirmed_effects import verify_reconstruction
from v5_server.business.h09_sqlite_store import canonical, digest


def refresh_lineage(store, baseline_sha256):
    """Offline full audit for a same-ID, same-database runtime refresh."""
    if not store.is_import_sealed() or not store.full_verify():
        raise ValueError('refresh-store-invalid')
    imports = store._conn.execute('SELECT source_sha256, original_json FROM legacy_imports').fetchall()
    if len(imports) != 1 or imports[0][0] != baseline_sha256 or digest(imports[0][1]) != baseline_sha256:
        raise ValueError('refresh-baseline-invalid')
    fields = store._conn.execute('SELECT payload_sha256, commit_id FROM current_fields WHERE singleton=1').fetchone()
    if fields is None or fields[1] != store.commit_id:
        raise ValueError('refresh-fields-invalid')
    header = {'binding':dict(store.binding), 'revision':str(store.revision), 'commit_id':store.commit_id,
              'fields_sha256':fields[0], 'heads':{name:{'count':head.count,'chain_head':head.chain_head}
                                                   for name,head in store.heads.items()}}
    reconstruction = verify_reconstruction(store)
    return {'format':'sqlite-runtime-refresh-v1', 'save_id':store.save_id, 'binding':dict(store.binding),
            'baseline_sha256':baseline_sha256, 'revision':str(store.revision), 'commit_id':store.commit_id,
            'header_sha256':digest(canonical(header)), 'snapshot_sha256':digest(canonical(reconstruction['snapshot']))}


def verify_refresh(store, lineage):
    keys = {'format','save_id','binding','baseline_sha256','revision','commit_id','header_sha256','snapshot_sha256'}
    if type(lineage) is not dict or set(lineage) != keys or lineage.get('format') != 'sqlite-runtime-refresh-v1':
        raise ValueError('refresh-lineage-invalid')
    if refresh_lineage(store, lineage['baseline_sha256']) != lineage:
        raise ValueError('refresh-source-changed')
    return lineage


def verify_pair(source, target, lineage):
    expected_keys = {"format", "source_save_id", "target_save_id", "baseline_sha256", "binding",
                     "revision", "commit_id", "header_sha256"}
    if (type(lineage) is not dict or set(lineage) != expected_keys
            or lineage["format"] != "sqlite-verified-fork-v1"
            or source.save_id != lineage["source_save_id"] or target.save_id != lineage["target_save_id"]
            or source.binding != lineage["binding"] or target.binding != lineage["binding"]):
        raise ValueError("promotion-lineage-invalid")

    def inspect(store):
        if not store.is_import_sealed() or not store.full_verify():
            raise ValueError("promotion-store-invalid")
        imports = store._conn.execute("SELECT source_sha256, original_json FROM legacy_imports").fetchall()
        if (len(imports) != 1 or imports[0][0] != lineage["baseline_sha256"]
                or digest(imports[0][1]) != lineage["baseline_sha256"]):
            raise ValueError("promotion-baseline-invalid")
        fields = store._conn.execute("SELECT payload_sha256, commit_id FROM current_fields WHERE singleton=1").fetchone()
        if fields is None or fields[1] != store.commit_id:
            raise ValueError("promotion-fields-invalid")
        header = {"binding": dict(store.binding), "revision": str(store.revision), "commit_id": store.commit_id,
                  "fields_sha256": fields[0], "heads": {name: {"count": head.count, "chain_head": head.chain_head}
                                                         for name, head in store.heads.items()}}
        reconstruction = verify_reconstruction(store)
        return header, digest(canonical(reconstruction["snapshot"]))

    source_header, source_snapshot = inspect(source)
    target_header, target_snapshot = inspect(target)
    if (source_header != target_header or source_snapshot != target_snapshot
            or source_header["revision"] != lineage["revision"]
            or source_header["commit_id"] != lineage["commit_id"]
            or digest(canonical(source_header)) != lineage["header_sha256"]):
        raise ValueError("promotion-source-changed")
    return {"revision": source_header["revision"], "commit_id": source_header["commit_id"],
            "header_sha256": lineage["header_sha256"], "snapshot_sha256": source_snapshot}
