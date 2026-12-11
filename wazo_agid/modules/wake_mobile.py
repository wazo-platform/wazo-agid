# Copyright 2019-2026 The Wazo Authors  (see the AUTHORS file)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

from datetime import datetime, timezone

from psycopg2.extras import DictCursor

from wazo_agid import agid


def _get_mobile_fallback(cursor: DictCursor, user_uuid: str) -> tuple[bool, str, str]:
    cursor.execute(
        "SELECT userfeatures.mobile_fallback_enabled, "
        "userfeatures.mobilephonenumber, "
        "linefeatures.context "
        "FROM userfeatures "
        "LEFT JOIN user_line "
        "ON user_line.user_id = userfeatures.id AND user_line.main_line "
        "LEFT JOIN linefeatures ON linefeatures.id = user_line.line_id "
        "WHERE userfeatures.uuid = %s",
        (user_uuid,),
    )
    row = cursor.fetchone()
    if not row:
        return False, '', ''
    return (
        row['mobile_fallback_enabled'],
        row['mobilephonenumber'],
        row['context'] or '',
    )


def wake_mobile(agi: agid.FastAGI, cursor: DictCursor, args: list[str]) -> None:
    user_uuid = args[0]
    should_wake_mobile = agi.get_variable('WAZO_WAIT_FOR_MOBILE') or False

    if not should_wake_mobile:
        return

    video_enabled = agi.get_variable('WAZO_VIDEO_ENABLED')
    ring_time = (
        agi.get_variable('WAZO_RING_TIME') or agi.get_variable('WAZO_RINGSECONDS') or 30
    )
    timestamp = datetime.now(tz=timezone.utc).isoformat()
    fallback_enabled, mobile_phone_number, line_context = _get_mobile_fallback(
        cursor, user_uuid
    )
    agi.appexec(
        'UserEvent',
        f'Pushmobile,WAZO_DST_UUID: {user_uuid},WAZO_VIDEO_ENABLED: {video_enabled},'
        f'WAZO_RING_TIME: {ring_time},'
        f'WAZO_TIMESTAMP: {timestamp},'
        f'WAZO_DST_MOBILE_FALLBACK_ENABLED: {int(fallback_enabled)},'
        f'WAZO_DST_MOBILE_PHONE_NUMBER: {mobile_phone_number},'
        f'WAZO_DST_LINE_CONTEXT: {line_context}',
    )


agid.register(wake_mobile)
