#!/usr/bin/env python3
"""Host gate for the field-note -> exact current-note share path.

This is not Android, receiver, SAF, or persistent-permission evidence. It mirrors
only the real ID/owner/private filtering contract and statically checks that the
product path uses the same stable ID instead of note titles or list position.
"""
import copy
import json
import re
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
MAIN=(ROOT/"src/main/java/com/supercubegame/pockettodo/MainActivity.java").read_text()
EDITOR=(ROOT/"src/main/java/com/supercubegame/pockettodo/NoteEditorScreen.java").read_text()
HELPER=(ROOT/"src/main/java/com/supercubegame/pockettodo/FieldNoteShareSelection.java").read_text()
UUID_RE=re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")

def need(x,msg):
    if not x: raise AssertionError(msg)

def static_contract():
    need("void openNoteShareForNote(long activityId,String noteId,android.view.View anchor)" in MAIN,"direct_share_method_missing")
    need("FieldNoteShareSelection.read(sql,activityId,fieldId,note)" in MAIN,"product_not_using_shared_transaction_helper")
    need("sql.beginTransaction()" in MAIN and "sql.setTransactionSuccessful()" in MAIN,"share_read_transaction_missing")
    need("public static Result read" in HELPER and "inTransaction()" in HELPER,"helper_not_transaction_bound")
    need("WHERE n.id=?" in MAIN,"direct_share_not_exact_id_query")
    need("selectShareBlocks(choice)" in MAIN,"transaction_result_not_used_directly")
    need("Selected note or field link expired" in HELPER,"stale_note_not_fail_closed")
    need('"note-share-current"' in EDITOR,"current_note_share_control_missing")
    need("openNoteShareForNote(activityId,s.noteId,v)" in EDITOR,"editor_does_not_pass_activity_and_selected_id")
    need("openFieldNoteShareForNote(activityId,fieldId,s.noteId,v)" in EDITOR,"field_editor_does_not_bind_field_id")
    need("void openFieldNoteShareForNote(long activityId,String fieldId,String noteId,android.view.View anchor)" in MAIN,"field_share_method_missing")
    need("fn.field_id=?" in HELPER and "f.archived=0" in HELPER,"field_share_does_not_revalidate_link_or_archive")
    prep=MAIN[MAIN.index("private byte[][] prepareShare"):MAIN.index("/** Preview the actual ZIP",MAIN.index("private byte[][] prepareShare"))]
    need("b.assetId" in prep and "original_asset_id" not in prep,"share_uses_current_asset_only_not_private_origin")
    need("s.noteId.equals(selectedNote)" in EDITOR,"editor_share_not_bound_to_current_selection")
    # The generic entry point must refuse an already-busy screen before setting
    # sharing, and clear only its own request if work is abandoned.
    generic=MAIN[MAIN.index("void openNoteShare(){"):MAIN.index("private static String shortLabel",MAIN.index("void openNoteShare(){"))]
    need("if(sharing||pendingShare!=null||!screen.workAvailable())return;" in generic,"generic_share_missing_work_available_gate")
    need("final Object request=new Object();shareRequest=request;" in generic,"generic_share_missing_request_identity")
    need("ignored->{" in generic and "shareRequest==request" in generic,"generic_share_missing_abandoned_owner_guard")
    need("shareRequest!=request" in generic,"generic_share_old_callback_can_open_new_share")
    # Explicitly reject the tempting title/list-index implementation.
    block=MAIN[MAIN.index("void openNoteShareForNote"):MAIN.index("/** Explicit note/block selection",MAIN.index("void openNoteShareForNote"))]
    need("WHERE n.title" not in block and "ORDER BY n.rowid" not in block,"direct_share_re_resolves_by_title_or_list")

def share(notes, selected_note, selected_blocks):
    # Product's loadShareChoice/prepareShare contract represented as a host model.
    rows=[n for n in notes if n["id"]==selected_note]
    need(len(rows)==1,"Selected note disappeared")
    note=rows[0]
    candidates=[b for b in note["blocks"] if not b["private"]]
    keys={b["id"] for b in candidates}
    need(selected_blocks and set(selected_blocks)<=keys,"unknown_or_empty_block_selection")
    return [(note["id"],b["id"],b["kind"],b.get("asset")) for b in candidates if b["id"] in selected_blocks]

def selftest():
    static_contract(); positives=negatives=0
    # Same title and same block ID are intentional: only compound/current note ID
    # may identify the field note; the sibling belongs to another activity.
    field_note={"id":"11111111-1111-4111-8111-111111111111","activity":7,"title":"Same", "blocks":[
        {"id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","kind":"TEXT","private":False,"text":"field body"},
        {"id":"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb","kind":"IMAGE","private":False,"asset":"d"*64},
        {"id":"cccccccc-cccc-4ccc-8ccc-cccccccccccc","kind":"IMAGE","private":True,"asset":"o"*64},
    ]}
    sibling={"id":"22222222-2222-4222-8222-222222222222","activity":8,"title":"Same", "blocks":[
        {"id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","kind":"TEXT","private":False,"text":"wrong activity"}]}
    notes=[field_note,sibling]
    got=share(notes,field_note["id"],[field_note["blocks"][1]["id"],field_note["blocks"][0]["id"]])
    need([x[0] for x in got]==[field_note["id"],field_note["id"]],"same_title_or_block_crossed_activity"); positives+=1
    need(not any(x[3]=="o"*64 for x in got),"private_original_included"); positives+=1
    # Explicitly selecting a private block is rejected by the same criterion.
    for label,fn in [
        ("stale_deleted",lambda:share([sibling],field_note["id"],[field_note["blocks"][0]["id"]])),
        ("wrong_activity_same_title",lambda:share(notes,sibling["title"],[field_note["blocks"][0]["id"]])),
        ("private_only",lambda:share(notes,field_note["id"],[field_note["blocks"][2]["id"]])),
        ("unknown_block",lambda:share(notes,field_note["id"],["dddddddd-dddd-4ddd-8ddd-dddddddddddd"])),
    ]:
        try: fn()
        except AssertionError: negatives+=1
        else: raise AssertionError("negative_survived:"+label)
    # Field context is revalidated separately from generic note sharing.
    def field_share(rows,activity,field,note,blocks):
        row=[x for x in rows if x["id"]==note and x.get("activity")==activity]
        need(len(row)==1 and row[0].get("field_link")==field and not row[0].get("field_archived",False),"field_selection_expired")
        return share(rows,note,blocks)
    linked=copy.deepcopy(field_note);linked["field_link"]="field-a";linked["field_archived"]=False
    need(field_share([linked,sibling],7,"field-a",field_note["id"],[field_note["blocks"][0]["id"]])[0][0]==field_note["id"],"field_linked_exact_note"); positives+=1
    for label,rows in [("unlinked",[{**linked,"field_link":None},sibling]),("archived",[{**linked,"field_archived":True},sibling])]:
        try: field_share(rows,7,"field-a",field_note["id"],[field_note["blocks"][0]["id"]])
        except AssertionError: negatives+=1
        else: raise AssertionError("negative_survived:"+label)
    print("FIELD_NOTE_SHARE_HOST "+json.dumps({"status":"PASS","positive":positives,"negative":negatives,"scope":"SOURCE_CONTRACT_AND_ID_MODEL_NOT_ANDROID_OR_RECEIVER"},sort_keys=True))

if __name__=="__main__": selftest()
