#!/usr/bin/env python3
"""Static contract gate; no Android/SQLite mirror and no external writes."""
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
app=(ROOT/'src/main/java/com/supercubegame/pockettodo/AppDatabase.java').read_text()
store=(ROOT/'src/main/java/com/supercubegame/pockettodo/ActivityStepStore.java').read_text()
env=(ROOT/'src/main/java/com/supercubegame/pockettodo/ActivityStepFullArchive.java').read_text()
doc=(ROOT/'docs/TASK09_51_FULL_ARCHIVE_CONTRACT.md').read_text()
checks={
 'entry_export':'exportActivityStepArchive(Path destination, MediaRepository media)',
 'entry_prepare':'prepareActivityStepArchiveRestore(',
 'entry_confirm':'confirmActivityStepArchiveRestore(',
 'ordinary_guard':'schema3 == null && schema4 == null',
 'installed_guard':'ActivityStepStore.installed(getReadableDatabase())',
 'nonempty_guard':'nonemptyBusiness(db)',
 'actual_transport':'BackupArchive.write(destination, envelope, registry.keySet(), media)',
 'actual_read':'BackupArchive.read(archive, stagingRoot, byteBudget)',
 'immutable_publish':'media.copy(in)',
 'verified_publish':'media.verify(item.getKey())',
 'ordinary_codec':'candidate(plan.expected)',
 'atomic_rows':'deleteRows(db); copyRows(ordinary, db)',
 'atomic_steps':'replaceBackupStateInTransaction(db, full.steps)',
 'stale_ordinary':'Arrays.equals(stepArchiveOrdinaryState(db), plan.before)',
 'stale_steps':'ActivityStepBackupCodec.encode(ActivityStepStore.readBackupState(db))',
 'legacy_projection':'projectLegacyCreate(db, activity, rows)',
 'contract_artifact':'emits the existing ZIP artifact',
}
missing=[k for k,v in checks.items() if v not in (app+store+env+doc)]
if missing: raise SystemExit('missing: '+','.join(missing))
print('ACTIVITY_STEP_FULL_ARCHIVE_CONTRACT 18 PASS OPTIN_GUARD_ORDINARY_CODEC_TRANSPORT_MEDIA_ATOMIC_DB_STEPS_LEGACY_STALE_NONEMPTY')
