# Copyright 2021-2026 The Wazo Authors  (see the AUTHORS file)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import re
import time
from textwrap import dedent
from uuid import uuid4

import pytest
from hamcrest import assert_that, calling, raises

from wazo_agid import dialplan_variables as dv

from .helpers.agid import AGIFailException
from .helpers.base import BaseAssetLaunchingHelper
from .helpers.constants import SUBTENANT_UUID, TENANT_UUID
from .helpers.database import Extension, UserFeatures


def test_monitoring(base_asset: BaseAssetLaunchingHelper) -> None:
    recv_vars, recv_cmds = base_asset.agid.monitoring()
    assert recv_cmds['Status'] == 'OK'


def test_incoming_user_set_features_with_dstid(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        sip = queries.insert_endpoint_sip()
        user, line, extension = queries.insert_user_line_extension(
            firstname='Firstname',
            lastname='Lastname',
            exten='1801',
            endpoint_sip_uuid=sip['uuid'],
        )

    variables = {
        'WAZO_USERID': user['id'],
        'WAZO_DSTID': user['id'],
        'WAZO_DST_EXTEN_ID': extension['id'],
        'WAZO_CALLORIGIN': 'patate',
        'WAZO_SRCNUM': extension['exten'],
        'WAZO_DSTNUM': 1800,
        'WAZO_BASE_CONTEXT': extension['context'],
        'WAZO_USER_MOH_UUID': '',
        'WAZO_CALL_RECORD_ACTIVE': '0',
        'WAZO_FROMGROUP': '0',
        dv.PATH: '',
        f'PJSIP_ENDPOINT({line["name"]},webrtc)': 'no',
        f'PJSIP_DIAL_CONTACTS({line["name"]})': 'contact',
        'CHANNEL(videonativeformat)': '1',
    }
    recv_vars, recv_cmds = base_asset.agid.incoming_user_set_features(
        variables=variables
    )

    assert recv_cmds['FAILURE'] is False

    assert recv_vars[dv.DST_USERNUM] == extension['exten']
    assert recv_vars['WAZO_DST_USER_CONTEXT'] == extension['context']
    assert recv_vars['WAZO_DST_NAME'] == 'Firstname Lastname'
    assert recv_vars[dv.DST_REDIRECTING_NAME] == 'Firstname Lastname'
    assert recv_vars[dv.DST_REDIRECTING_NUM] == extension['exten']
    assert recv_vars['WAZO_DST_UUID'] == user['uuid']
    assert recv_vars['WAZO_DST_TENANT_UUID'] == user['tenant_uuid']
    assert recv_vars['WAZO_INTERFACE'] == 'contact'
    assert recv_vars['WAZO_CALLOPTIONS'] == ''
    assert recv_vars[f'__{dv.CALLEE_SIMULTCALLS}'] == str(user['simultcalls'])
    assert recv_vars['WAZO_RINGSECONDS'] == str(user['ringseconds'])
    assert recv_vars['WAZO_ENABLEDND'] == str(user['enablednd'])
    assert recv_vars[dv.ENABLEVOICEMAIL] == str(user['enablevoicemail'])
    assert recv_vars[dv.MAILBOX] == ''
    assert recv_vars[dv.MAILBOX_CONTEXT] == ''
    assert recv_vars[dv.USEREMAIL] == ''
    assert recv_vars['WAZO_ENABLEUNC'] == str(user['enableunc'])
    assert recv_vars[dv.FWD_USER_UNC_ACTION] == 'none'
    assert recv_vars[dv.FWD_USER_UNC_ACTIONARG1] == ''
    assert recv_vars[dv.FWD_USER_UNC_ACTIONARG2] == ''
    assert recv_vars[dv.FWD_USER_BUSY_ACTION] == 'none'
    assert recv_vars[dv.FWD_USER_BUSY_ISDA] == '1'
    assert recv_vars[dv.FWD_USER_BUSY_ACTIONARG1] == ''
    assert recv_vars[dv.FWD_USER_BUSY_ACTIONARG2] == ''
    assert recv_vars[dv.FWD_USER_NOANSWER_ACTION] == 'none'
    assert recv_vars[dv.FWD_USER_NOANSWER_ISDA] == '1'
    assert recv_vars[dv.FWD_USER_NOANSWER_ACTIONARG1] == ''
    assert recv_vars[dv.FWD_USER_NOANSWER_ACTIONARG2] == ''
    assert recv_vars[dv.FWD_USER_CONGESTION_ACTION] == 'none'
    assert recv_vars[dv.FWD_USER_CONGESTION_ISDA] == '1'
    assert recv_vars[dv.FWD_USER_CONGESTION_ACTIONARG1] == ''
    assert recv_vars[dv.FWD_USER_CONGESTION_ACTIONARG2] == ''
    assert recv_vars[dv.FWD_USER_CHANUNAVAIL_ACTION] == 'none'
    assert recv_vars[dv.FWD_USER_CHANUNAVAIL_ISDA] == '1'
    assert recv_vars[dv.FWD_USER_CHANUNAVAIL_ACTIONARG1] == ''
    assert recv_vars[dv.FWD_USER_CHANUNAVAIL_ACTIONARG2] == ''
    assert recv_vars['CHANNEL(musicclass)'] == user['musiconhold']
    assert recv_vars['WAZO_CALL_RECORD_SIDE'] == 'caller'
    assert recv_vars['WAZO_USERPREPROCESS_SUBROUTINE'] == ''
    assert recv_vars['WAZO_MOBILEPHONENUMBER'] == ''
    assert recv_vars['WAZO_VIDEO_ENABLED'] == '1'
    assert recv_vars[dv.PATH] == 'user'
    assert recv_vars[dv.PATH_ID] == str(user['id'])


def _setup_bsfilter(
    queries, strategy: str, enablednd: int
) -> tuple[UserFeatures, Extension]:
    boss_sip = queries.insert_endpoint_sip()
    secretary_sip = queries.insert_endpoint_sip()
    boss_user, _, boss_extension = queries.insert_user_line_extension(
        firstname='Boss',
        exten='1801',
        endpoint_sip_uuid=boss_sip['uuid'],
        enablednd=enablednd,
    )
    secretary_user, _, __ = queries.insert_user_line_extension(
        firstname='Secretary',
        exten='1802',
        endpoint_sip_uuid=secretary_sip['uuid'],
    )
    call_filter = queries.insert_call_filter(
        bosssecretary=strategy,
        callfrom='all',
    )
    queries.insert_call_filter_member(
        type='user',
        bstype='boss',
        typeval=boss_user['id'],
        callfilterid=call_filter['id'],
        active=1,
    )
    queries.insert_call_filter_member(
        type='user',
        bstype='secretary',
        typeval=secretary_user['id'],
        callfilterid=call_filter['id'],
        active=1,
    )
    return boss_user, boss_extension


def test_incoming_user_set_features_with_bsfilter(base_asset: BaseAssetLaunchingHelper):
    tests = [
        ('bossfirst-simult', {'enablednd': 0}, 'bossfirst-simult'),
        ('bossfirst-simult', {'enablednd': 1}, 'secretary-simult'),
    ]

    for args, kwargs, expected_mode in tests:
        with base_asset.db.queries() as queries:
            boss_user, boss_extension = _setup_bsfilter(queries, args, **kwargs)

            variables = {
                'WAZO_USERID': boss_user['id'],
                'WAZO_DSTID': boss_user['id'],
                'WAZO_DST_EXTEN_ID': boss_extension['id'],
                'WAZO_CALLORIGIN': 'patate',
                'WAZO_SRCNUM': '1234',
                'WAZO_DSTNUM': boss_extension['exten'],
                'WAZO_BASE_CONTEXT': boss_extension['context'],
            }
            recv_vars, recv_cmds = base_asset.agid.incoming_user_set_features(
                variables=variables
            )

            assert recv_cmds['FAILURE'] is False

            assert recv_vars['WAZO_CALLFILTER'] == '1'
            assert recv_vars['WAZO_CALLFILTER_MODE'] == expected_mode


def test_agent_get_options(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        agent = queries.insert_agent(number='1111', tenant_uuid=TENANT_UUID)
        agent_parallel = queries.insert_agent(number='2222', tenant_uuid=SUBTENANT_UUID)

    # get agent by number
    recv_vars, recv_cmds = base_asset.agid.agent_get_options(
        agent['tenant_uuid'],
        agent['number'],
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['WAZO_AGENTEXISTS'] == '1'
    assert recv_vars['WAZO_AGENTPASSWD'] == ''
    assert recv_vars['WAZO_AGENTID'] == str(agent['id'])
    assert recv_vars['WAZO_AGENTNUM'] == agent['number']
    assert recv_vars['CHANNEL(language)'] == agent['language']

    recv_vars, recv_cmds = base_asset.agid.agent_get_options(
        agent_parallel['tenant_uuid'],
        agent['number'],
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['WAZO_AGENTEXISTS'] == '0'

    # get agent by id
    recv_vars, recv_cmds = base_asset.agid.agent_get_options(
        agent['tenant_uuid'],
        f'*{agent["id"]}',
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['WAZO_AGENTEXISTS'] == '1'
    assert recv_vars['WAZO_AGENTPASSWD'] == ''
    assert recv_vars['WAZO_AGENTID'] == str(agent['id'])
    assert recv_vars['WAZO_AGENTNUM'] == agent['number']
    assert recv_vars['CHANNEL(language)'] == agent['language']

    # can't find agent by id in other tenant
    recv_vars, recv_cmds = base_asset.agid.agent_get_options(
        agent_parallel['tenant_uuid'],
        f'*{agent["id"]}',
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['WAZO_AGENTEXISTS'] == '0'


def test_agent_get_status(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        agent = queries.insert_agent()

    base_asset.agentd.expect_get_agent_status(agent['id'], agent['tenant_uuid'])
    recv_vars, recv_cmds = base_asset.agid.agent_get_status(
        agent['tenant_uuid'],
        agent['id'],
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars[dv.AGENT_LOGIN_STATUS] == 'logged_in'

    assert base_asset.agentd.verify_get_agent_status_called(agent['id']) is True


def test_agent_login(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        agent = queries.insert_agent()
        extension = queries.insert_extension()
        line = queries.insert_line()

    base_asset.agentd.expect_agent_login(
        agent['id'],
        agent['tenant_uuid'],
        extension['context'],
        extension['exten'],
        'PJSIP/' + line['name'],
    )
    recv_vars, recv_cmds = base_asset.agid.agent_login(
        agent['tenant_uuid'],
        agent['id'],
        extension['exten'],
        extension['context'],
        'PJSIP/' + line['name'],
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars[dv.AGENTSTATUS] == 'logged'

    assert base_asset.agentd.verify_agent_login_called(agent['id']) is True


def test_agent_logoff(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        agent = queries.insert_agent()

    base_asset.agentd.expect_agent_logoff(agent['id'], agent['tenant_uuid'])

    recv_vars, recv_cmds = base_asset.agid.agent_logoff(
        agent['tenant_uuid'],
        agent['id'],
    )

    assert recv_cmds['FAILURE'] is False
    assert base_asset.agentd.verify_agent_logoff_called(agent['id']) is True


def test_callback(base_asset: BaseAssetLaunchingHelper):
    pytest.xfail('Will fail until WAZO-578 is fixed')

    with base_asset.db.queries() as queries:
        extension = queries.insert_extension()

    extension_number, context = extension['exten'], extension['context']
    variables = {
        'WAZO_SRCNUM': extension_number,
        'AST_CONFIG(asterisk.conf,directories,astspooldir)': '/var/spool/asterisk',
    }
    chown = 'asterisk:asterisk'
    base_asset.filesystem.create_path('/var/spool/asterisk/tmp', chown=chown)
    base_asset.filesystem.create_path('/var/spool/asterisk/outgoing', chown=chown)

    recv_vars, recv_cmds = base_asset.agid.callback(context, variables=variables)
    assert recv_cmds['FAILURE'] is False

    file_name = base_asset.filesystem.find_file(
        '/var/spool/asterisk/outgoing/', f'{extension_number}-*.call'
    )
    assert file_name
    expected_content = dedent(f'''\
        Channel: Local/{extension_number}@{context}
        MaxRetries: 0
        RetryTime: 30
        WaitTime: 30
        CallerID: {extension_number}
        Set: {dv.DISACONTEXT}={context}
        Context: wazo-callbackdisa
        Extension: s
        ''').strip('\n')
    assert base_asset.filesystem.read_file(file_name) == expected_content


def test_callerid_extend(base_asset: BaseAssetLaunchingHelper):
    recv_vars, recv_cmds = base_asset.agid.callerid_extend('en')

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['WAZO_SRCTON'] == 'en'


def test_callerid_forphones_without_reverse_lookup(
    base_asset: BaseAssetLaunchingHelper,
):
    recv_vars, recv_cmds = base_asset.agid.callerid_forphones(
        calleridname='name',
        callerid='numero',
    )

    assert recv_cmds['FAILURE'] is False


def test_callerid_forphones_with_reverse_lookup_unknown(
    base_asset: BaseAssetLaunchingHelper,
):
    base_asset.dird.expect_reverse_lookup_succeeds(
        ['numero'],
        '00000000-0000-0000-0000-000000000000',
        'Mr. Numero',
    )
    recv_vars, recv_cmds = base_asset.agid.callerid_forphones(
        calleridname='unknown',
        callerid='numero',
        WAZO_INCALL_ID=1,
        WAZO_TENANT_UUID=TENANT_UUID,
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_cmds['SET CALLERID'] == r'\"Mr. Numero\" <numero>'


def test_callerid_forphones_with_reverse_lookup_unknown_tenant_in_canada(
    base_asset: BaseAssetLaunchingHelper,
):
    with base_asset.db.queries() as queries:
        tenant = queries.insert_tenant(country='CA')

    # Input, International, E164, National
    base_asset.dird.expect_reverse_lookup_succeeds(
        [
            '5551234567',
            '+1 555-123-4567',
            '+15551234567',
            '(555) 123-4567',
            '1 (555) 123-4567',
            '5551234567',
        ],
        '00000000-0000-0000-0000-000000000000',
        'Mr. Numero',
    )
    recv_vars, recv_cmds = base_asset.agid.callerid_forphones(
        calleridname='unknown',
        callerid='5551234567',
        WAZO_INCALL_ID=1,
        WAZO_TENANT_UUID=tenant['uuid'],
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_cmds['SET CALLERID'] == r'\"Mr. Numero\" <5551234567>'


def test_callerid_forphones_with_reverse_lookup_unknown_tenant_unkown_country(
    base_asset: BaseAssetLaunchingHelper,
):
    with base_asset.db.queries() as queries:
        tenant = queries.insert_tenant(country=None)

    base_asset.dird.expect_reverse_lookup_fails(
        ['+15551234567'],
        '00000000-0000-0000-0000-000000000000',
    )
    recv_vars, recv_cmds = base_asset.agid.callerid_forphones(
        calleridname='unknown',
        callerid='5551234567',
        WAZO_INCALL_ID=1,
        WAZO_TENANT_UUID=tenant['uuid'],
    )

    assert recv_cmds['FAILURE'] is False
    assert 'SET CALLERID' not in recv_cmds


def test_callerid_forphones_with_reverse_lookup_unkown_number_format(
    base_asset: BaseAssetLaunchingHelper,
):
    with base_asset.db.queries() as queries:
        tenant = queries.insert_tenant(country=None)

    base_asset.dird.expect_reverse_lookup_fails(
        ['346346'],
        '00000000-0000-0000-0000-000000000000',
    )
    recv_vars, recv_cmds = base_asset.agid.callerid_forphones(
        calleridname='unknown',
        callerid='346346',
        WAZO_INCALL_ID=1,
        WAZO_TENANT_UUID=tenant['uuid'],
    )

    assert recv_cmds['FAILURE'] is False
    assert 'SET CALLERID' not in recv_cmds


def test_callerid_forphones_with_reverse_lookup_auth_fail(
    base_asset: BaseAssetLaunchingHelper,
):
    with base_asset.db.queries() as queries:
        tenant = queries.insert_tenant(country=None)

    base_asset.dird.expect_reverse_lookup_fails_authentication(
        ['346346'],
        '00000000-0000-0000-0000-000000000000',
    )
    recv_vars, recv_cmds = base_asset.agid.callerid_forphones(
        calleridname='unknown',
        callerid='346346',
        WAZO_INCALL_ID=1,
        WAZO_TENANT_UUID=tenant['uuid'],
    )

    assert recv_cmds['FAILURE'] is False
    assert 'SET CALLERID' not in recv_cmds


def test_callerid_forphones_with_reverse_lookup_different_country_number_format_e164(
    base_asset: BaseAssetLaunchingHelper,
):
    with base_asset.db.queries() as queries:
        tenant = queries.insert_tenant(country='CA')

    base_asset.dird.expect_reverse_lookup_succeeds(
        [
            '+33123456789',
            '+33 1 23 45 67 89',
            '+33123456789',
            '01 23 45 67 89',
            '011 33 1 23 45 67 89',
            '0123456789',
        ],
        '00000000-0000-0000-0000-000000000000',
        'French number',
    )
    recv_vars, recv_cmds = base_asset.agid.callerid_forphones(
        calleridname='unknown',
        callerid='+33123456789',
        WAZO_INCALL_ID=1,
        WAZO_TENANT_UUID=tenant['uuid'],
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_cmds['SET CALLERID'] == r'\"French number\" <+33123456789>'


def test_callerid_forphones_with_reverse_lookup_different_country_number_format_nanp(
    base_asset: BaseAssetLaunchingHelper,
):
    with base_asset.db.queries() as queries:
        tenant = queries.insert_tenant(country='CA')

    base_asset.dird.expect_reverse_lookup_succeeds(
        [
            '01133123456789',
            '+33 1 23 45 67 89',
            '+33123456789',
            '01 23 45 67 89',
            '011 33 1 23 45 67 89',
            '0123456789',
        ],
        '00000000-0000-0000-0000-000000000000',
        'French number',
    )
    recv_vars, recv_cmds = base_asset.agid.callerid_forphones(
        calleridname='unknown',
        callerid='01133123456789',  # NANP format
        WAZO_INCALL_ID=1,
        WAZO_TENANT_UUID=tenant['uuid'],
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_cmds['SET CALLERID'] == r'\"French number\" <01133123456789>'


def test_callfilter(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        user = queries.insert_user()
        call_filter = queries.insert_call_filter()
        call_filter_member = queries.insert_call_filter_member(
            type='user',
            typeval=user['id'],
            callfilterid=call_filter['id'],
            active=1,
        )

    variables = {
        'WAZO_USERID': user['id'],
    }
    recv_vars, recv_cmds = base_asset.agid.callfilter(
        call_filter_member['id'], variables=variables
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars[dv.BSFILTERENABLED] == '0'


def test_call_recording_start(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        user = queries.insert_user()

    variables = {
        'WAZO_CALL_RECORD_ACTIVE': '0',
    }

    base_asset.calld.expect_calls_record_start(1)

    recv_vars, recv_cmds = base_asset.agid.call_recording(
        agi_channel=f'Local/id-{user["id"]}@default-0000000a1;1',
        agi_uniqueid='1',
        variables=variables,
    )

    assert base_asset.calld.verify_calls_record_start_called(1) is True
    base_asset.calld.clear()

    assert recv_cmds['FAILURE'] is False


def test_call_recording_pause(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        user = queries.insert_user()

    variables = {
        'WAZO_CALL_RECORD_ACTIVE': '1',
    }

    base_asset.calld.expect_calls_record_pause(1)

    recv_vars, recv_cmds = base_asset.agid.call_recording(
        agi_channel=f'Local/id-{user["id"]}@default-0000000a1;1',
        agi_uniqueid='1',
        variables=variables,
    )

    assert base_asset.calld.verify_calls_record_pause_called(1) is True
    base_asset.calld.clear()

    assert recv_cmds['FAILURE'] is False


def test_call_recording_resume(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        user = queries.insert_user()

    variables = {
        'WAZO_CALL_RECORD_ACTIVE': '1',
        'WAZO_RECORDING_PAUSED': '1',
    }

    base_asset.calld.expect_calls_record_resume(1)

    recv_vars, recv_cmds = base_asset.agid.call_recording(
        agi_channel=f'Local/id-{user["id"]}@default-0000000a1;1',
        agi_uniqueid='1',
        variables=variables,
    )

    assert base_asset.calld.verify_calls_record_resume_called(1) is True
    base_asset.calld.clear()

    assert recv_cmds['FAILURE'] is False


def test_call_record_caller(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        user = queries.insert_user(call_record_outgoing_internal_enabled=1)

    variables = {
        'WAZO_CALL_RECORD_ACTIVE': '0',
        'WAZO_USERUUID': user['uuid'],
        'WAZO_TENANT_UUID': user['tenant_uuid'],
        'WAZO_CALLORIGIN': 'intern',
        dv.OUTCALL_ID: '',
    }

    recv_vars, recv_cmds = base_asset.agid.record_caller(
        agi_channel=f'Local/id-{user["id"]}@default-0000000a1;1',
        agi_uniqueid='1',
        variables=variables,
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars[f'__{dv.RECORD_PENDING}'] == '1'
    assert recv_vars[f'__{dv.RECORD_TARGET_CHANNEL}'] == '1'


def test_record_answered(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        user = queries.insert_user()

    variables = {
        dv.RECORD_PENDING: '1',
        'WAZO_CALL_RECORD_ACTIVE': '0',
        dv.RECORD_TARGET_CHANNEL: '1',
        'WAZO_TENANT_UUID': user['tenant_uuid'],
    }

    base_asset.calld.expect_calls_record_start(1)

    recv_vars, recv_cmds = base_asset.agid.record_answered(
        agi_channel=f'Local/id-{user["id"]}@default-0000000a1;1',
        agi_uniqueid='1',
        variables=variables,
    )

    assert base_asset.calld.verify_calls_record_start_called(1) is True
    base_asset.calld.clear()

    assert recv_cmds['FAILURE'] is False


def test_check_diversion_hold_time(base_asset: BaseAssetLaunchingHelper):
    queue_name = 'queue-wait-time'
    with base_asset.db.queries() as queries:
        queue = queries.insert_queue(name=queue_name, waittime=5)

    variables = {
        'WAZO_DSTID': queue['id'],
        f'QUEUE_WAITING_COUNT({queue_name})': '1',
        'QUEUEHOLDTIME': '6',
    }

    recv_vars, recv_cmds = base_asset.agid.check_diversion(variables=variables)

    assert recv_cmds['FAILURE'] is False
    assert recv_vars[dv.DIVERT_EVENT] == 'DIVERT_HOLDTIME'
    assert recv_vars['WAZO_FWD_TYPE'] == 'QUEUE_QWAITTIME'


def test_check_diversion_wait_ratio(base_asset: BaseAssetLaunchingHelper):
    queue_name = 'queue-wait-ratio'
    with base_asset.db.queries() as queries:
        queue = queries.insert_queue(name=queue_name, waitratio=1.2)

    variables = {
        'WAZO_DSTID': queue['id'],
        f'QUEUE_WAITING_COUNT({queue_name})': '2',
        f'QUEUE_MEMBER({queue_name},logged)': '2',
    }

    recv_vars, recv_cmds = base_asset.agid.check_diversion(variables=variables)

    assert recv_cmds['FAILURE'] is False
    assert recv_vars[dv.DIVERT_EVENT] == 'DIVERT_CA_RATIO'
    assert recv_vars['WAZO_FWD_TYPE'] == 'QUEUE_QWAITRATIO'


def test_check_schedule(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        user = queries.insert_user()
        schedule = queries.insert_schedule()
        schedule_path = queries.insert_schedule_path(
            schedule_id=schedule['id'], pathid=user['id']
        )
        queries.insert_schedule_time(
            mode='closed',
            schedule_id=schedule['id'],
            action='sound',
            actionid='1',
            actionargs='arg2',
        )

    variables = {
        dv.PATH: schedule_path['path'],
        dv.PATH_ID: str(schedule_path['path_id']),
    }

    recv_vars, recv_cmds = base_asset.agid.check_schedule(variables=variables)

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['WAZO_SCHEDULE_STATUS'] == 'closed'
    assert recv_vars[dv.PATH] == ''
    assert recv_vars[dv.FWD_SCHEDULE_OUT_ACTION] == 'sound'
    assert recv_vars[dv.FWD_SCHEDULE_OUT_ACTIONARG1] == '1'
    assert recv_vars[dv.FWD_SCHEDULE_OUT_ACTIONARG2] == 'arg2'


def test_ignore_b_option(base_asset: BaseAssetLaunchingHelper):
    variables = {
        'WAZO_CALLOPTIONS': 'Xb(foobaz^s^1)B(foobar^s^1)',
    }

    recv_vars, recv_cmds = base_asset.agid.ignore_b_option(variables=variables)

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['WAZO_CALLOPTIONS'] == 'XB(foobar^s^1)'


def test_format_and_set_outgoing_caller_id(base_asset: BaseAssetLaunchingHelper):
    variables = {
        dv.SELECTED_CALLER_ID: '4185551234',
        dv.TRUNK_CID_FORMAT: '+E164',
        'WAZO_TENANT_COUNTRY': 'CA',
    }

    recv_vars, recv_cmds = base_asset.agid.format_and_set_outgoing_caller_id(
        variables=variables
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['CALLERID(all)'] == '\\"+14185551234\\" <+14185551234>'
    assert 'REDIRECTING(from-num,i)' not in recv_vars.keys()
    assert 'REDIRECTING(from-name,i)' not in recv_vars.keys()


def test_format_and_set_outgoing_diversion(base_asset: BaseAssetLaunchingHelper):
    variables = {
        dv.SELECTED_CALLER_ID: '4185551234',
        dv.TRUNK_CID_FORMAT: '+E164',
        dv.DST_REDIRECTING_EXTERN_NUM: '4185551234',
        'WAZO_DST_REDIRECTING_EXTERN_NAME': 'test',
        'WAZO_TENANT_COUNTRY': 'CA',
    }

    recv_vars, recv_cmds = base_asset.agid.format_and_set_outgoing_caller_id(
        variables=variables
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['REDIRECTING(from-num,i)'] == '+14185551234'
    assert recv_vars['REDIRECTING(from-name,i)'] == 'test'


def test_format_and_set_outgoing_caller_id_cannot_be_parsed(
    base_asset: BaseAssetLaunchingHelper,
):
    variables = {
        dv.SELECTED_CALLER_ID: '4185551234',
        dv.TRUNK_CID_FORMAT: '+E164',
        'WAZO_TENANT_COUNTRY': '',
    }

    recv_vars, recv_cmds = base_asset.agid.format_and_set_outgoing_caller_id(
        variables=variables
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['CALLERID(all)'] == '\\"4185551234\\" <4185551234>'


def test_fwdundoall(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        user = queries.insert_user()

    variables = {
        'WAZO_USERID': user['id'],
    }
    base_asset.confd.expect_update_forwards(
        user['id'],
        {
            forward: {'enabled': False}
            for forward in ('busy', 'noanswer', 'unconditional')
        },
    )
    recv_vars, recv_cmds = base_asset.agid.fwdundoall(variables=variables)

    assert recv_cmds['FAILURE'] is False
    assert base_asset.confd.verify_update_forwards_called(user['id']) is True


def test_getring(base_asset: BaseAssetLaunchingHelper):
    variables = {
        dv.REAL_NUMBER: '1001',
        dv.REAL_CONTEXT: 'default',
        'WAZO_CALLORIGIN': 'patate',
        'WAZO_FWD_REFERER': 'foo:bar',
        dv.CALLFORWARDED: '1',
    }

    recv_vars, recv_cmds = base_asset.agid.getring(variables=variables)

    assert recv_cmds['FAILURE'] is False
    assert recv_vars[dv.PHONETYPE] == 'linksys'
    assert recv_vars[dv.RINGTYPE] == 'test-ring'


def test_get_user_interfaces(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        user, line_1, extension_1 = queries.insert_user_line_extension(
            exten='1802',
            endpoint_sip_uuid=queries.insert_endpoint_sip()['uuid'],
        )
        line_2 = queries.insert_line(typeval=user['id'])
        queries.insert_user_line(user['id'], line_2['id'])

    shared_lines = f'SCCP/{line_1["name"]}&PJSIP/{line_2["name"]}'
    variables = {
        f'HINT({user["uuid"]}@usersharedlines)': shared_lines,
        f'PJSIP_ENDPOINT({line_2["name"]},webrtc)': 'no',
        f'PJSIP_DIAL_CONTACTS({line_2["name"]})': 'contact',
    }
    recv_vars, recv_cmds = base_asset.agid.get_user_interfaces(
        user['uuid'], variables=variables
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['WAZO_USER_INTERFACES'] == f'SCCP/{line_1["name"]}&contact'


def test_group_answered_call(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        user = queries.insert_user(call_record_incoming_external_enabled=1)
        extension = queries.insert_extension(typeval=user['id'])
        line = queries.insert_line(
            typeval=user['id'],
            context=extension['context'],
            endpoint_sip_uuid=queries.insert_endpoint_sip()['uuid'],
        )
        queries.insert_extension_line(extension['id'], line['id'])
        queries.insert_user_line(user['id'], line['id'], main_line=True)

    variables = {
        'WAZO_CALL_RECORD_ACTIVE': '0',
        'WAZO_CALLORIGIN': 'extern',
    }

    full_variables = {
        '${BRIDGEPEER}': 'PJSIP/test-000001',
        '${CHANNEL(uniqueid)}': '1',
    }

    base_asset.calld.expect_calls_record_start(1)

    recv_vars, recv_cmds = base_asset.agid.group_answered_call(
        agi_channel=f'Local/{extension["exten"]}@{extension["context"]}-0000000a1;1',
        agi_uniqueid='1',
        variables=variables,
        full_variables=full_variables,
    )

    assert base_asset.calld.verify_calls_record_start_called(1) is True
    base_asset.calld.clear()

    assert recv_cmds['FAILURE'] is False


def test_group_member_add(base_asset: BaseAssetLaunchingHelper):
    base_asset.confd.expect_groups_get(2, {'name': 'test-group'})

    recv_vars, recv_cmds = base_asset.agid.group_member_add(
        'tenant-uuid',
        'user-uuid',
        '2',
    )

    assert base_asset.confd.verify_groups_get_called(2) is True
    base_asset.confd.clear()

    assert recv_cmds['FAILURE'] is False
    peer = 'user-uuid@usersharedlines'
    expected_cmd = f'test-group,Local/{peer},,,,hint:{peer}'
    assert recv_cmds['EXEC AddQueueMember'] == expected_cmd


def test_group_member_present(base_asset: BaseAssetLaunchingHelper):
    base_asset.confd.expect_groups_get(2, {'name': 'test-group'})

    recv_vars, recv_cmds = base_asset.agid.group_member_present(
        'tenant-uuid',
        'user-uuid',
        '2',
        variables={
            'QUEUE_MEMBER_LIST(test-group)': 'Local/user-uuid@usersharedlines',
        },
    )

    assert base_asset.confd.verify_groups_get_called(2) is True
    base_asset.confd.clear()

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['WAZO_GROUP_MEMBER_PRESENT'] == '1'


def test_group_member_remove(base_asset: BaseAssetLaunchingHelper):
    base_asset.confd.expect_groups_get(2, {'name': 'test-group'})

    recv_vars, recv_cmds = base_asset.agid.group_member_remove(
        'tenant-uuid',
        'user-uuid',
        '2',
    )

    assert base_asset.confd.verify_groups_get_called(2) is True
    base_asset.confd.clear()

    assert recv_cmds['FAILURE'] is False
    expected_cmd = 'test-group,Local/user-uuid@usersharedlines'
    assert recv_cmds['EXEC RemoveQueueMember'] == expected_cmd


def test_handle_fax(base_asset: BaseAssetLaunchingHelper):
    variables = {
        'WAZO_DSTNUM': 'default',
    }
    recv_vars, recv_cmds = base_asset.agid.handle_fax(
        '/var/lib/wazo-agid/blank.tiff', 'test@localhost', variables=variables
    )
    assert recv_cmds['FAILURE'] is False

    expected = '-o /var/lib/wazo-agid/blank.pdf /var/lib/wazo-agid/blank.tiff'
    assert base_asset.filesystem.read_file('/tmp/last_tiff2pdf_cmd.txt') == expected

    options = [
        '-e set copy=no',
        '-e set from=no-reply+fax@wazo.community',
        '-e set realname=\'Wazo Fax\'',
        '-e set use_from=yes',
        '-s Reception de FAX vers default',
        '-a /var/lib/wazo-agid/blank.pdf -- test@localhost',
    ]
    expected = ' '.join(options)
    assert base_asset.filesystem.read_file('/tmp/last_mutt_cmd.txt') == expected


def test_in_callerid(base_asset: BaseAssetLaunchingHelper):
    number = '+155555555555'
    recv_vars, recv_cmds = base_asset.agid.in_callerid(
        agi_callerid=number,
        agi_calleridname=number,
    )
    assert recv_cmds['FAILURE'] is False
    assert recv_vars['CALLERID(all)'] == '\\"00155555555555\\" <00155555555555>'


def test_incoming_agent_set_features(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        agent = queries.insert_agent(preprocess_subroutine='test-subroutine')
        queries.insert_agent_login_status(
            agent_id=agent['id'], state_interface='test-device'
        )

    variables = {
        'WAZO_QUEUEOPTIONS': 'hitPwxk',
    }
    recv_vars, recv_cmds = base_asset.agid.incoming_agent_set_features(
        agent['id'], variables=variables
    )
    assert recv_cmds['FAILURE'] is False
    assert recv_vars[dv.AGENT_INTERFACE] == 'test-device'
    assert recv_vars[dv.AGENTPREPROCESS_SUBROUTINE] == 'test-subroutine'
    assert recv_vars[dv.QUEUECALLOPTIONS] == 'hitwxk'


def test_incoming_conference_set_features(base_asset: BaseAssetLaunchingHelper):
    name = 'My Conférence'
    with base_asset.db.queries() as queries:
        conference = queries.insert_conference(name=name)

    variables = {
        'WAZO_DSTID': conference['id'],
    }
    recv_vars, recv_cmds = base_asset.agid.incoming_conference_set_features(
        variables=variables
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['WAZO_CONFBRIDGE_ID'] == str(conference['id'])
    assert recv_vars['WAZO_CONFBRIDGE_TENANT_UUID'] == conference['tenant_uuid']
    assert (
        recv_vars['WAZO_CONFBRIDGE_BRIDGE_PROFILE']
        == f'wazo-bridge-profile-{conference["id"]}'
    )
    assert (
        recv_vars['WAZO_CONFBRIDGE_USER_PROFILE']
        == f'wazo-user-profile-{conference["id"]}'
    )
    assert recv_vars['WAZO_CONFBRIDGE_MENU'] == 'wazo-default-user-menu'
    assert recv_vars['WAZO_CONFBRIDGE_PREPROCESS_SUBROUTINE'] == ''
    assert recv_cmds['EXEC CELGenUserEvent'] == f'WAZO_CONFERENCE, NAME: {name}'


def test_incoming_did_set_features(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        call = queries.insert_incoming_call(
            preprocess_subroutine='test-subroutine', greeting_sound='test-sound'
        )
        extension = queries.insert_extension(type='incall', typeval=call['id'])

    variables = {
        dv.INCALL_ID: call['id'],
        'WAZO_DSTID': call['id'],
    }
    recv_vars, recv_cmds = base_asset.agid.incoming_did_set_features(
        variables=variables
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars[dv.DIDPREPROCESS_SUBROUTINE] == 'test-subroutine'
    assert recv_vars[dv.EXTENPATTERN] == extension['exten']
    assert recv_vars[dv.PATH] == 'incall'
    assert recv_vars[dv.PATH_ID] == str(call['id'])
    assert recv_vars[dv.REAL_CONTEXT] == extension['context']
    assert recv_vars[dv.REAL_NUMBER] == extension['exten']
    assert recv_vars['WAZO_GREETING_SOUND'] == 'test-sound'


def test_incoming_group_set_features(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        group = queries.insert_group(
            name='incoming_group_set_features',
            label='incoming group set features',
            timeout=25,
            user_timeout=10,
            ring_strategy='linear',
            retry_delay=5,
            dtmf_record_toggle=True,
            ignore_forward=0,
        )
        extension = queries.insert_extension(type='group', typeval=group['id'])
        for event in ('noanswer', 'congestion', 'busy', 'chanunavail'):
            queries.insert_dial_action(
                event=event,
                category='group',
                categoryval=group['id'],
                action='group',
                actionarg1=f'{event}-actionarg1',
                actionarg2=f'{event}-actionarg2',
            )

    variables = {
        'WAZO_DSTID': group['id'],
        'WAZO_FWD_REFERER': group['id'],
        dv.PATH: None,
    }
    recv_vars, recv_cmds = base_asset.agid.incoming_group_set_features(
        variables=variables
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['WAZO_GROUPOPTIONS'] == 'r'
    assert recv_vars[dv.GROUPNEEDANSWER] == '0'
    assert recv_vars[dv.REAL_NUMBER] == extension['exten']
    assert recv_vars[dv.REAL_CONTEXT] == extension['context']
    assert recv_vars['__WAZO_GROUPNAME'] == 'incoming_group_set_features'
    assert recv_vars['WAZO_GROUP_LABEL'] == 'incoming group set features'
    assert recv_vars[dv.GROUP_TIMEOUT] == '25'
    assert recv_vars['WAZO_GROUP_USER_TIMEOUT'] == '10'
    assert recv_vars['__WAZO_RING_TIME'] == '10'
    assert recv_vars['WAZO_GROUP_STRATEGY'] == 'linear'
    assert recv_vars['WAZO_GROUP_RETRY_DELAY'] == '5'
    assert recv_vars[f'__{dv.GROUP_DTMF_RECORD_TOGGLE_ENABLED}'] == '1'

    assert recv_vars[dv.FWD_GROUP_NOANSWER_ACTION] == 'group'
    assert recv_vars[dv.FWD_GROUP_NOANSWER_ISDA] == '1'
    assert recv_vars[dv.FWD_GROUP_NOANSWER_ACTIONARG1] == 'noanswer-actionarg1'
    assert recv_vars[dv.FWD_GROUP_NOANSWER_ACTIONARG2] == 'noanswer-actionarg2'
    assert recv_vars[dv.FWD_GROUP_CONGESTION_ACTION] == 'group'
    assert recv_vars[dv.FWD_GROUP_CONGESTION_ISDA] == '1'
    assert recv_vars[dv.FWD_GROUP_CONGESTION_ACTIONARG1] == 'congestion-actionarg1'
    assert recv_vars[dv.FWD_GROUP_CONGESTION_ACTIONARG2] == 'congestion-actionarg2'
    assert recv_vars[dv.FWD_GROUP_BUSY_ACTION] == 'group'
    assert recv_vars[dv.FWD_GROUP_BUSY_ISDA] == '1'
    assert recv_vars[dv.FWD_GROUP_BUSY_ACTIONARG1] == 'busy-actionarg1'
    assert recv_vars[dv.FWD_GROUP_BUSY_ACTIONARG2] == 'busy-actionarg2'
    assert recv_vars[dv.FWD_GROUP_CHANUNAVAIL_ACTION] == 'group'
    assert recv_vars[dv.FWD_GROUP_CHANUNAVAIL_ISDA] == '1'
    assert recv_vars[dv.FWD_GROUP_CHANUNAVAIL_ACTIONARG1] == 'chanunavail-actionarg1'
    assert recv_vars[dv.FWD_GROUP_CHANUNAVAIL_ACTIONARG2] == 'chanunavail-actionarg2'

    assert recv_vars[dv.PATH] == 'group'
    assert recv_vars[dv.PATH_ID] == str(group['id'])
    assert recv_vars['WAZO_CALL_RECORD_SIDE'] == 'caller'
    assert (
        re.match(r'^[a-f0-9\-]{36}$', recv_vars['__WAZO_LOCAL_CHAN_MATCH_UUID'])
        is not None
    )


def test_incoming_group_set_features_linear_with_music(
    base_asset: BaseAssetLaunchingHelper,
):
    with base_asset.db.queries() as queries:
        group = queries.insert_group(
            name='incoming_group_set_features_linear',
            timeout=25,
            user_timeout=10,
            ring_strategy='linear',
            retry_delay=5,
            music_on_hold='some-music-class',
            ignore_forward=1,
        )

    variables = {
        'WAZO_DSTID': group['id'],
        'WAZO_FWD_REFERER': group['id'],
        dv.PATH: None,
    }
    recv_vars, recv_cmds = base_asset.agid.incoming_group_set_features(
        variables=variables
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['WAZO_GROUPOPTIONS'] == 'im'
    assert recv_vars[dv.GROUPNEEDANSWER] == '1'
    assert recv_vars[dv.GROUP_TIMEOUT] == '25'
    assert recv_vars['WAZO_GROUP_USER_TIMEOUT'] == '10'
    assert recv_vars['__WAZO_RING_TIME'] == '10'
    assert recv_vars['WAZO_GROUP_STRATEGY'] == 'linear'
    assert recv_vars['WAZO_GROUP_RETRY_DELAY'] == '5'


def test_linear_group_check_timeout_initial(base_asset: BaseAssetLaunchingHelper):
    variables = {
        'WAZO_DSTID': '1',
        dv.GROUP_TIMEOUT: 25,
        'WAZO_GROUP_USER_TIMEOUT': 5,
    }
    start_time = time.time()
    recv_vars, recv_cmds = base_asset.agid.linear_group_check_timeout(
        variables=variables
    )
    post_time = time.time()

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['WAZO_GROUP_START_TIME'] and (
        start_time <= float(recv_vars['WAZO_GROUP_START_TIME']) <= post_time
    )
    assert recv_vars['WAZO_DIAL_TIMEOUT'] and (
        float(recv_vars['WAZO_DIAL_TIMEOUT']) == 5
    )
    assert 'WAZO_GROUP_TIMEOUT_EXPIRED' not in recv_vars


def test_linear_group_check_timeout_not_expired(base_asset: BaseAssetLaunchingHelper):
    start_time = time.time() - 21
    variables = {
        'WAZO_DSTID': '1',
        dv.GROUP_TIMEOUT: 25,
        'WAZO_GROUP_START_TIME': start_time,
        'WAZO_GROUP_USER_TIMEOUT': 5,
    }
    recv_vars, recv_cmds = base_asset.agid.linear_group_check_timeout(
        variables=variables
    )

    assert recv_cmds['FAILURE'] is False
    assert 'WAZO_GROUP_TIMEOUT_EXPIRED' not in recv_vars
    assert recv_vars['WAZO_DIAL_TIMEOUT'] and (
        float(recv_vars['WAZO_DIAL_TIMEOUT']) < 5
    )


def test_linear_group_check_timeout_expired(base_asset: BaseAssetLaunchingHelper):
    start_time = time.time() - 25
    variables = {
        'WAZO_DSTID': '1',
        dv.GROUP_TIMEOUT: 25,
        'WAZO_GROUP_START_TIME': start_time,
        'WAZO_GROUP_USER_TIMEOUT': 5,
    }
    recv_vars, recv_cmds = base_asset.agid.linear_group_check_timeout(
        variables=variables
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['WAZO_GROUP_TIMEOUT_EXPIRED'] == '1'


USER_INTERFACE_RE = re.compile(r'Local/([a-f0-9\-]+)@usersharedlines')


def test_linear_group_get_interfaces_user_members(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        users = [
            queries.insert_user(),
            queries.insert_user(),
            queries.insert_user(),
            queries.insert_user(),
        ]
        group = queries.insert_group()
        members = [
            queries.insert_group_user_member(
                groupname=group['name'], userid=user['id'], position=i
            )
            for i, user in enumerate(users, start=1)
        ]

    recv_vars, recv_cmds = base_asset.agid.linear_group_get_interfaces(
        group['id'], variables={}
    )

    assert recv_cmds['FAILURE'] is False

    assert 'WAZO_GROUP_LINEAR_INTERFACE_COUNT' in recv_vars
    assert recv_vars['WAZO_GROUP_LINEAR_INTERFACE_COUNT'] == str(len(users))

    assert {
        f'WAZO_GROUP_LINEAR_{i}_INTERFACE' for i in range(len(users))
    } <= recv_vars.keys()

    for member, user in zip(members, users):
        position = member['position']
        assert (
            match := USER_INTERFACE_RE.match(
                recv_vars[f'WAZO_GROUP_LINEAR_{position - 1}_INTERFACE']
            )
        )
        assert match.group(1) == user['uuid']


def test_linear_group_get_interfaces_user_members_dnd(
    base_asset: BaseAssetLaunchingHelper,
):
    with base_asset.db.queries() as queries:
        users = [
            queries.insert_user(),
            queries.insert_user(enablednd=True),
            queries.insert_user(),
            queries.insert_user(enablednd=True),
        ]
        group = queries.insert_group()
        members = [
            queries.insert_group_user_member(
                groupname=group['name'], userid=user['id'], position=i
            )
            for i, user in enumerate(users, start=1)
        ]

    expected_interface_count = sum(1 for user in users if not user['enablednd'])

    recv_vars, recv_cmds = base_asset.agid.linear_group_get_interfaces(
        group['id'], variables={}
    )

    assert recv_cmds['FAILURE'] is False

    assert 'WAZO_GROUP_LINEAR_INTERFACE_COUNT' in recv_vars
    assert recv_vars['WAZO_GROUP_LINEAR_INTERFACE_COUNT'] == str(
        expected_interface_count
    )

    assert {
        f'WAZO_GROUP_LINEAR_{i}_INTERFACE' for i in range(expected_interface_count)
    } <= recv_vars.keys()

    interface_vars = {
        i: recv_vars[f'WAZO_GROUP_LINEAR_{i}_INTERFACE']
        for i in range(expected_interface_count)
    }

    interface_index = 0
    for member, user in zip(members, users):
        if not user['enablednd']:
            assert (
                match := USER_INTERFACE_RE.match(
                    recv_vars[f'WAZO_GROUP_LINEAR_{interface_index}_INTERFACE']
                )
            )
            assert match.group(1) == user['uuid']
            interface_index += 1
        else:
            assert not any(
                user['uuid'] in interface for interface in interface_vars.values()
            )


def test_linear_group_get_interfaces_user_members_ring_in_use_disabled(
    base_asset: BaseAssetLaunchingHelper,
):
    with base_asset.db.queries() as queries:
        users = [
            queries.insert_user(),
            queries.insert_user(),
            queries.insert_user(),
            queries.insert_user(),
        ]
        group = queries.insert_group(ring_in_use=False)
        members = [
            queries.insert_group_user_member(
                groupname=group['name'], userid=user['id'], position=i
            )
            for i, user in enumerate(users, start=1)
        ]

    # two users are busy and two availables
    user_extension_states = {
        user['uuid']: ('INUSE' if i < 2 else 'NOT_INUSE')
        for i, user in enumerate(users)
    }

    available_users = [
        user for user in users if user_extension_states[user['uuid']] == 'NOT_INUSE'
    ]

    recv_vars, recv_cmds = base_asset.agid.linear_group_get_interfaces(
        group['id'],
        variables={
            f'EXTENSION_STATE({user_uuid}@usersharedlines)': state
            for user_uuid, state in user_extension_states.items()
        },
    )

    assert recv_cmds['FAILURE'] is False

    assert 'WAZO_GROUP_LINEAR_INTERFACE_COUNT' in recv_vars
    assert recv_vars['WAZO_GROUP_LINEAR_INTERFACE_COUNT'] == str(len(available_users))

    assert {
        f'WAZO_GROUP_LINEAR_{i}_INTERFACE' for i in range(len(available_users))
    } <= recv_vars.keys()

    observed_interface_index = 0
    for member, user in zip(members, users):
        if user_extension_states[user['uuid']] != 'INUSE':
            match = USER_INTERFACE_RE.match(
                recv_vars[f'WAZO_GROUP_LINEAR_{observed_interface_index}_INTERFACE']
            )
            assert match
            assert match.group(1) == user['uuid']
            observed_interface_index += 1
        else:
            assert not any(
                user['uuid'] in recv_vars[interface_variable]
                for interface_variable in recv_vars.keys()
                if interface_variable.startswith('WAZO_GROUP_LINEAR_')
                and interface_variable.endswith('_INTERFACE')
            )


EXTENSION_INTERFACE_RE = re.compile(r'Local/([a-f0-9\-]+)@(.+)')


def test_linear_group_get_interfaces_extension_members(
    base_asset: BaseAssetLaunchingHelper,
):
    with base_asset.db.queries() as queries:
        group = queries.insert_group()
        members = [
            queries.insert_group_extension_member(
                groupname=group['name'], exten=str(i), context='somecontext', position=i
            )
            for i in range(1, 6)
        ]

    recv_vars, recv_cmds = base_asset.agid.linear_group_get_interfaces(
        group['id'], variables={}
    )

    assert recv_cmds['FAILURE'] is False

    assert 'WAZO_GROUP_LINEAR_INTERFACE_COUNT' in recv_vars
    assert recv_vars['WAZO_GROUP_LINEAR_INTERFACE_COUNT'] == str(len(members))

    assert {
        f'WAZO_GROUP_LINEAR_{i}_INTERFACE' for i in range(len(members))
    } <= recv_vars.keys()

    for member in members:
        position = member['position']
        assert (
            match := EXTENSION_INTERFACE_RE.match(
                recv_vars[f'WAZO_GROUP_LINEAR_{position - 1}_INTERFACE']
            )
        )
        assert match.group(1) == member['exten']
        assert match.group(2) == member['context']


def test_incoming_queue_set_features(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        queue = queries.insert_queue(
            number='1234',
            context='default',
            timeout=25,
            data_quality=1,
            dtmf_record_toggle=True,
            hitting_callee=1,
            hitting_caller=1,
            retries=1,
            ring=1,
            url='localhost',
            announceoverride='override',
            preprocess_subroutine='subroutine',
            transfer_user=1,
            transfer_call=1,
            write_caller=1,
            write_calling=1,
            ignore_forward=1,
            mark_answered_elsewhere=1,
            queue_kwargs={
                'wrapuptime': 20,
                'musicclass': 'test-music',
            },
        )
        for event in ('noanswer', 'congestion', 'busy', 'chanunavail'):
            queries.insert_dial_action(
                event=event,
                category='queue',
                categoryval=queue['id'],
                action='queue',
                actionarg1=f'{event}-actionarg1',
                actionarg2=f'{event}-actionarg2',
            )
        pickup = queries.insert_pickup(tenant_uuid=queue['tenant_uuid'])
        queries.insert_pickup_member(
            pickupid=pickup['id'],
            membertype='queue',
            category='member',
            memberid=queue['id'],
        )

    variables = {
        'WAZO_DSTID': queue['id'],
        'WAZO_FWD_REFERER': queue['id'],
        dv.PATH: '',
    }
    recv_vars, recv_cmds = base_asset.agid.incoming_queue_set_features(
        variables=variables
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars[dv.REAL_NUMBER] == queue['number']
    assert recv_vars[dv.REAL_CONTEXT] == 'default'
    assert recv_vars['__WAZO_QUEUENAME'] == queue['name']
    assert recv_vars['WAZO_QUEUEOPTIONS'] == 'dhHnrtTxXiC'
    assert recv_vars[f'__{dv.QUEUE_DTMF_RECORD_TOGGLE_ENABLED}'] == '1'
    assert recv_vars[dv.QUEUENEEDANSWER] == '0'
    assert recv_vars[dv.QUEUEURL] == 'localhost'
    assert recv_vars[dv.QUEUEANNOUNCEOVERRIDE] == 'override'
    assert recv_vars[dv.QUEUEPREPROCESS_SUBROUTINE] == 'subroutine'
    assert recv_vars[dv.QUEUETIMEOUT] == '25'

    assert recv_vars[dv.FWD_QUEUE_NOANSWER_ACTION] == 'queue'
    assert recv_vars[dv.FWD_QUEUE_NOANSWER_ISDA] == '1'
    assert recv_vars[dv.FWD_QUEUE_NOANSWER_ACTIONARG1] == 'noanswer-actionarg1'
    assert recv_vars[dv.FWD_QUEUE_NOANSWER_ACTIONARG2] == 'noanswer-actionarg2'
    assert recv_vars[dv.FWD_QUEUE_CONGESTION_ACTION] == 'queue'
    assert recv_vars[dv.FWD_QUEUE_CONGESTION_ISDA] == '1'
    assert recv_vars[dv.FWD_QUEUE_CONGESTION_ACTIONARG1] == 'congestion-actionarg1'
    assert recv_vars[dv.FWD_QUEUE_CONGESTION_ACTIONARG2] == 'congestion-actionarg2'
    assert recv_vars[dv.FWD_QUEUE_BUSY_ACTION] == 'queue'
    assert recv_vars[dv.FWD_QUEUE_BUSY_ISDA] == '1'
    assert recv_vars[dv.FWD_QUEUE_BUSY_ACTIONARG1] == 'busy-actionarg1'
    assert recv_vars[dv.FWD_QUEUE_BUSY_ACTIONARG2] == 'busy-actionarg2'
    assert recv_vars[dv.FWD_QUEUE_CHANUNAVAIL_ACTION] == 'queue'
    assert recv_vars[dv.FWD_QUEUE_CHANUNAVAIL_ISDA] == '1'
    assert recv_vars[dv.FWD_QUEUE_CHANUNAVAIL_ACTIONARG1] == 'chanunavail-actionarg1'
    assert recv_vars[dv.FWD_QUEUE_CHANUNAVAIL_ACTIONARG2] == 'chanunavail-actionarg2'

    assert recv_vars[dv.QUEUESTATUS] == 'ok'
    assert recv_vars[dv.PATH] == 'queue'
    assert recv_vars[dv.PATH_ID] == str(queue['id'])
    assert recv_vars['WAZO_CALL_RECORD_SIDE'] == 'caller'
    assert recv_vars['CHANNEL(musicclass)'] == 'test-music'
    assert recv_vars['__QUEUEWRAPUPTIME'] == '20'
    assert recv_vars[dv.PICKUPGROUP] == str(pickup['id'])
    assert (
        re.match(r'^[a-f0-9\-]{36}$', recv_vars['__WAZO_LOCAL_CHAN_MATCH_UUID'])
        is not None
    )


def test_outgoing_user_set_features(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        user = queries.insert_user(outcallerid='anonymous', enablexfer=1)
        call = queries.insert_outgoing_call(
            preprocess_subroutine='test-subroutine', hangupringtime=10
        )
        sip = queries.insert_endpoint_sip()
        trunk = queries.insert_trunk(
            endpoint_sip_uuid=sip['uuid'],
            outgoing_caller_id_format='national',
        )
        queries.insert_outgoing_call_trunk(
            outcallid=call['id'], trunkfeaturesid=trunk['id']
        )

        dial_pattern = queries.insert_dial_pattern(callerid='123456', typeid=call['id'])
        extension = queries.insert_extension(type='outcall', typeval=call['id'])

    variables = {
        'WAZO_USERID': user['id'],
        'WAZO_USERUUID': user['uuid'],
        'WAZO_DSTID': dial_pattern['id'],
        'WAZO_DSTNUM': extension['exten'],
        'WAZO_SRCNUM': extension['exten'],
        'WAZO_BASE_CONTEXT': extension['context'],
        'WAZO_PAI_FORMAT': 'tel:{number}',
        'WAZO_TENANT_UUID': '',
        'PJSIP_HEADER(read,To)': '"Test"<123456@1.2.3.4>',
        'PJSIP_PARSE_URI(<123456@1.2.3.4>,host)': '1.2.3.4',
        dv.PATH: '',
    }
    recv_vars, recv_cmds = base_asset.agid.outgoing_user_set_features(
        agi_channel='test', variables=variables
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['WAZO_CALLOPTIONS'] == 'T'
    assert recv_vars['CHANNEL(musicclass)'] == 'default'
    assert recv_vars['WAZO_INTERFACE0'] == 'PJSIP'
    assert recv_vars['WAZO_OUTGOING_CALLER_ID_FORMAT0'] == 'national'
    assert recv_vars[f'{dv.TRUNK_EXTEN}0'] == f'{extension["exten"]}@{sip["name"]}'
    assert recv_vars[f'{dv.TRUNK_SUFFIX}0'] == ''
    assert recv_vars[dv.OUTCALL_PREPROCESS_SUBROUTINE] == 'test-subroutine'
    assert recv_vars[dv.HANGUP_RING_TIME] == '10'
    assert recv_vars[dv.OUTCALL_ID] == str(call['id'])
    assert recv_vars[dv.PATH] == 'outcall'
    assert recv_vars[dv.PATH_ID] == str(call['id'])
    assert recv_vars['WAZO_CALL_RECORD_SIDE'] == 'caller'
    assert recv_vars['CALLERID(pres)'] == 'prohib'
    assert recv_vars['WAZO_OUTGOING_ANONYMOUS_CALL'] == '1'
    assert recv_vars['_WAZO_OUTCALL_PAI_NUMBER'] == '123456'
    assert recv_vars[f'__{dv.TRUNK_HOST}'] == '1.2.3.4'


def test_meeting_user(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        meeting = queries.insert_meeting()

    variables = {
        'WAZO_TENANT_UUID': meeting['tenant_uuid'],
    }

    # Lookup by UUID
    recv_vars, recv_cmds = base_asset.agid.meeting_user(
        f'wazo-meeting-{meeting["uuid"]}',
        variables=variables,
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['WAZO_MEETING_NAME'] == meeting['name']
    assert recv_vars['WAZO_MEETING_UUID'] == meeting['uuid']

    # Lookup by number
    recv_vars, recv_cmds = base_asset.agid.meeting_user(
        meeting['number'],
        variables=variables,
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['WAZO_MEETING_NAME'] == meeting['name']
    assert recv_vars['WAZO_MEETING_UUID'] == meeting['uuid']


def test_paging(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        user = queries.insert_user()
        sip = queries.insert_endpoint_sip()
        paging = queries.insert_paging(
            timeout=25,
            duplex=1,
            ignore=1,
            quiet=1,
            record=1,
            commented=0,
            announcement_play=1,
            announcement_file='sounds.wav',
        )
        queries.insert_paging_user(
            userfeaturesid=user['id'], pagingid=paging['id'], caller=1
        )
        queries.insert_paging_user(
            userfeaturesid=user['id'], pagingid=paging['id'], caller=0
        )
        line_1 = queries.insert_line(typeval=user['id'], endpoint_sip_uuid=sip['uuid'])
        line_2 = queries.insert_line(typeval=user['id'], endpoint_sip_uuid=sip['uuid'])
        queries.insert_user_line(user['id'], line_1['id'])
        queries.insert_user_line(user['id'], line_2['id'])

    variables = {
        'WAZO_USERID': user['id'],
    }

    recv_vars, recv_cmds = base_asset.agid.paging(
        paging['number'],
        variables=variables,
    )

    assert recv_cmds['FAILURE'] is False
    assert f'PJSIP/{line_1["name"]}' in recv_vars[dv.PAGING_LINES]
    assert f'PJSIP/{line_2["name"]}' in recv_vars[dv.PAGING_LINES]
    assert recv_vars[dv.PAGING_TIMEOUT] == '25'
    tenant_uuid = paging['tenant_uuid']
    opts_part_1 = 'sb(paging^add-sip-headers^1)dqri'
    opts_part_2 = f'A(/var/lib/wazo/sounds/tenants/{tenant_uuid}/playback/sounds.wav)'
    assert recv_vars[dv.PAGING_OPTS] == f'{opts_part_1}{opts_part_2}'


def test_phone_get_features(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        voicemail = queries.insert_voicemail(skipcheckpass='1')
        user = queries.insert_user(
            enablevoicemail=1,
            voicemailid=voicemail['id'],
            enableonlinerec=1,
            call_record_outgoing_external_enabled=1,
            call_record_outgoing_internal_enabled=1,
            call_record_incoming_external_enabled=1,
            call_record_incoming_internal_enabled=1,
            incallfilter=1,
            enablednd=1,
        )
    variables = {
        'WAZO_USERID': user['id'],
    }
    # Lookup by UUID
    base_asset.confd.expect_forwards(
        user['id'],
        {
            'busy': {'destination': 'dest-busy', 'enabled': True},
            'noanswer': {'destination': 'dest-noanswer', 'enabled': True},
            'unconditional': {
                'destination': 'dest-unconditional',
                'enabled': False,
            },
        },
    )
    recv_vars, recv_cmds = base_asset.agid.phone_get_features(variables=variables)

    assert recv_cmds['FAILURE'] is False

    assert recv_vars[dv.ENABLEVOICEMAIL] == '1'
    assert recv_vars[dv.CALLRECORD] == '1'
    assert recv_vars[dv.INCALLFILTER] == '1'
    assert recv_vars['WAZO_ENABLEDND'] == '1'

    assert recv_vars[dv.ENABLEBUSY] == '1'
    assert recv_vars[dv.DESTBUSY] == 'dest-busy'
    assert recv_vars[dv.ENABLERNA] == '1'
    assert recv_vars[dv.DESTRNA] == 'dest-noanswer'
    assert recv_vars['WAZO_ENABLEUNC'] == '0'
    assert recv_vars[dv.DESTUNC] == 'dest-unconditional'


def test_phone_progfunckey_devstate(base_asset: BaseAssetLaunchingHelper):
    AGENTSTATICLOGIN_EXTEN = '31'
    with base_asset.db.queries() as queries:
        user = queries.insert_user()

    variables = {
        'WAZO_USERID': user['id'],
    }

    recv_vars, recv_cmds = base_asset.agid.phone_progfunckey_devstate(
        'agentstaticlogin',
        'ONHOLD',
        'dest',
        variables=variables,
    )

    assert recv_cmds['FAILURE'] is False
    var = f'DEVICE_STATE(Custom:*735{user["id"]}***2{AGENTSTATICLOGIN_EXTEN}*dest)'
    assert recv_vars[var] == 'ONHOLD'


def test_phone_progfunckey(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        user = queries.insert_user()
        extension = queries.insert_feature_extension(feature='fwdbusy')

    variables = {
        'WAZO_USERID': user['id'],
    }

    recv_vars, recv_cmds = base_asset.agid.phone_progfunckey(
        f'{user["id"]}*{extension["exten"]}',
        variables=variables,
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars[dv.PHONE_PROGFUNCKEY] == extension['exten']
    assert recv_vars[dv.PHONE_PROGFUNCKEY_FEATURE] == 'fwdbusy'


def test_provision_autoprov(base_asset: BaseAssetLaunchingHelper):
    base_asset.confd.expect_devices(
        {
            'items': [{'ip': '192.168.1.1', 'id': 1}],
            'total': 1,
        }
    )
    base_asset.confd.expect_devices_autoprov(1)
    base_asset.confd.expect_devices_synchronize(1)

    recv_vars, recv_cmds = base_asset.agid.provision(
        'autoprov',
        '192.168.1.1:1234',
    )

    assert (
        base_asset.confd.verify_devices_called(
            search_term='autoprov', negate_search=True
        )
        is True
    )
    assert base_asset.confd.verify_devices_autoprov_called(1) is True
    assert base_asset.confd.verify_devices_synchronize_called(1) is True
    base_asset.confd.clear()
    assert recv_cmds['FAILURE'] is False
    assert recv_vars[dv.PROV_OK] == '1'


def test_provision_add_device(base_asset: BaseAssetLaunchingHelper):
    base_asset.confd.expect_devices(
        {
            'items': [{'ip': '192.168.1.2', 'id': 2}],
            'total': 1,
        }
    )
    base_asset.confd.expect_lines(
        {
            'items': [{'id': 1}],
            'total': 1,
        }
    )
    base_asset.confd.expect_lines_devices(1, 2)
    base_asset.confd.expect_devices_synchronize(2)

    recv_vars, recv_cmds = base_asset.agid.provision(
        '123',
        '192.168.1.2:1234',
    )

    assert base_asset.confd.verify_devices_called(search_term='autoprov') is True
    assert base_asset.confd.verify_lines_called() is True
    assert base_asset.confd.verify_lines_devices_called(1, 2) is True
    assert base_asset.confd.verify_devices_synchronize_called(2) is True
    base_asset.confd.clear()
    assert recv_cmds['FAILURE'] is False
    assert recv_vars[dv.PROV_OK] == '1'


def test_queue_answered_call(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        agent = queries.insert_agent()
        queries.insert_user(
            agent_id=agent['id'], call_record_incoming_external_enabled=1
        )

    variables = {
        'WAZO_CALL_RECORD_ACTIVE': '0',
        'WAZO_CALLORIGIN': 'extern',
    }

    full_variables = {
        '${BRIDGEPEER}': 'PJSIP/test-000001',
        '${CHANNEL(uniqueid)}': '1',
    }

    base_asset.calld.expect_calls_record_start(1)

    recv_vars, recv_cmds = base_asset.agid.queue_answered_call(
        agi_channel=f'Local/id-{agent["id"]}@agentcallback-0000000a1;1',
        agi_uniqueid='1',
        variables=variables,
        full_variables=full_variables,
    )

    assert base_asset.calld.verify_calls_record_start_called(1) is True
    base_asset.calld.clear()

    assert recv_cmds['FAILURE'] is False


def test_queue_skill_rule_set(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        skill_rule = queries.insert_queue_skill_rule()

    recv_vars, recv_cmds = base_asset.agid.queue_skill_rule_set(
        'queue_skill_rule_set',
        variables={
            'ARG2': f'timeout;{skill_rule["id"]};{{"opt1":1|"opt2": "val2"}}',
            dv.QUEUESKILLRULESET: 'call',
        },
    )

    assert recv_cmds['FAILURE'] is False
    assert (
        recv_vars[dv.QUEUESKILLRULESET]
        == f'skillrule-{skill_rule["id"]}(opt1=1,opt2=val2)'
    )
    assert recv_vars['ARG2_TIMEOUT'] == 'timeout'


def test_switchboard_set_features_no_switchboard(base_asset: BaseAssetLaunchingHelper):
    assert_that(
        calling(base_asset.agid.switchboard_set_features).with_args(
            'switchboard-not-found'
        ),
        raises(AGIFailException),
    )


def test_switchboard_set_features_fallback_no_fallback(
    base_asset: BaseAssetLaunchingHelper,
):
    with base_asset.db.queries() as queries:
        switchboard = queries.insert_switchboard()

    recv_vars, recv_cmds = base_asset.agid.switchboard_set_features(switchboard['uuid'])

    assert recv_cmds['FAILURE'] is False
    # resetting those variables is important when chaining switchboard forwards
    assert recv_vars['WAZO_SWITCHBOARD_FALLBACK_NOANSWER_ACTION'] == ''
    assert recv_vars['WAZO_SWITCHBOARD_FALLBACK_NOANSWER_ACTIONARG1'] == ''
    assert recv_vars['WAZO_SWITCHBOARD_FALLBACK_NOANSWER_ACTIONARG2'] == ''


def test_switchboard_set_features_with_fallback(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        fallbacks = {
            'noanswer': {
                'event': 'noanswer',
                'action': 'user',
                'actionarg1': '1',
                'actionarg2': '2',
            }
        }
        switchboard = queries.insert_switchboard(fallbacks=fallbacks)

    recv_vars, recv_cmds = base_asset.agid.switchboard_set_features(switchboard['uuid'])

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['WAZO_SWITCHBOARD_FALLBACK_NOANSWER_ACTION'] == 'user'
    assert recv_vars['WAZO_SWITCHBOARD_FALLBACK_NOANSWER_ACTIONARG1'] == '1'
    assert recv_vars['WAZO_SWITCHBOARD_FALLBACK_NOANSWER_ACTIONARG2'] == '2'
    assert recv_vars['WAZO_SWITCHBOARD_TIMEOUT'] == ''


def test_switchboard_set_features_with_timeout(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        switchboard = queries.insert_switchboard(timeout=42)

    recv_vars, recv_cmds = base_asset.agid.switchboard_set_features(switchboard['uuid'])

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['WAZO_SWITCHBOARD_TIMEOUT'] == '42'


def test_user_get_vmbox(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        context = queries.insert_context()
        voicemail = queries.insert_voicemail(context=context['name'], skipcheckpass='1')
        user, line, extension = queries.insert_user_line_extension(
            enablevoicemail=1,
            voicemail_id=voicemail['id'],
            context=context['name'],
        )

    variables = {
        'WAZO_USERID': user['id'],
        'WAZO_BASE_CONTEXT': context['name'],
    }
    recv_vars, recv_cmds = base_asset.agid.user_get_vmbox(
        extension['exten'], variables=variables
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars[dv.VMMAIN_OPTIONS] == 's'
    assert recv_vars[dv.MAILBOX] == voicemail['mailbox']
    assert recv_vars[dv.MAILBOX_CONTEXT] == context['name']


def test_user_set_call_rights(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        user, line, extension = queries.insert_user_line_extension()
        call_permission = queries.insert_call_permission(passwd='test')
        queries.insert_call_extension_permission(
            rightcallid=call_permission['id'], exten=extension['exten']
        )
        queries.insert_user_call_permission(
            typeval=user['id'], rightcallid=call_permission['id']
        )

    variables = {
        'WAZO_USERID': user['id'],
        'WAZO_DSTNUM': extension['exten'],
        dv.OUTCALL_ID: '42',
    }
    recv_vars, recv_cmds = base_asset.agid.user_set_call_rights(
        extension['exten'], variables=variables
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars[dv.AUTHORIZATION] == 'DENY'


def test_user_set_call_rights_outcall_with_hyphenated_number(
    base_asset: BaseAssetLaunchingHelper,
):
    dstnum = '9989-0695395788'
    with base_asset.db.queries() as queries:
        user, line, extension = queries.insert_user_line_extension()
        outcall = queries.insert_outgoing_call()
        # a call permission that matches and deny any destination number
        call_permission = queries.insert_call_permission(authorization=0)
        queries.insert_call_extension_permission(
            rightcallid=call_permission['id'], exten='_X.'
        )
        queries.insert_outcall_call_permission(
            type='outcall',
            typeval=str(outcall['id']),
            rightcallid=call_permission['id'],
        )

    variables = {
        'WAZO_USERID': user['id'],
        'WAZO_DSTNUM': dstnum,
        dv.OUTCALL_ID: str(outcall['id']),
    }
    recv_vars, recv_cmds = base_asset.agid.user_set_call_rights(
        dstnum, variables=variables
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars[dv.AUTHORIZATION] == 'DENY'


def test_vmbox_get_info(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        context = queries.insert_context()
        voicemail = queries.insert_voicemail(context=context['name'], skipcheckpass='1')
        user, line, extension = queries.insert_user_line_extension(
            enablevoicemail=1,
            voicemail_id=voicemail['id'],
            context=context['name'],
        )

    variables = {
        'WAZO_USERID': user['id'],
        dv.VMBOXID: voicemail['id'],
        'WAZO_BASE_CONTEXT': context['name'],
    }
    recv_vars, recv_cmds = base_asset.agid.vmbox_get_info(
        voicemail['mailbox'], variables=variables
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars[dv.VMMAIN_OPTIONS] == 's'
    assert recv_vars[dv.MAILBOX] == voicemail['mailbox']
    assert recv_vars[dv.MAILBOX_CONTEXT] == context['name']
    assert recv_vars[dv.MAILBOX_LANGUAGE] == 'fr_FR'


DATETIME_REGEX = r'(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(.\d{1,6})?\+00:00)'


def test_wake_mobile(base_asset: BaseAssetLaunchingHelper) -> None:
    with base_asset.db.queries() as queries:
        user = queries.insert_user()

    variables = {
        'WAZO_WAIT_FOR_MOBILE': '1',
        'WAZO_VIDEO_ENABLED': '1',
        'WAZO_RING_TIME': '42',
    }
    recv_cmds = base_asset.agid.wake_mobile(user['uuid'], variables=variables)[1]

    assert recv_cmds['FAILURE'] is False
    assert re.fullmatch(
        (
            rf'Pushmobile,WAZO_DST_UUID: {user["uuid"]},'
            rf'WAZO_VIDEO_ENABLED: 1,WAZO_RING_TIME: 42,'
            rf'WAZO_TIMESTAMP: {DATETIME_REGEX},'
            rf'WAZO_DST_MOBILE_FALLBACK_ENABLED: 0,'
            rf'WAZO_DST_MOBILE_PHONE_NUMBER: ,'
            rf'WAZO_DST_LINE_CONTEXT: '
        ),
        recv_cmds['EXEC UserEvent'],
    )


def test_wake_mobile_with_mobile_fallback(base_asset: BaseAssetLaunchingHelper) -> None:
    with base_asset.db.queries() as queries:
        context = queries.insert_context()
        user = queries.insert_user(
            mobilephonenumber='5551234567',
            mobile_fallback_enabled=True,
        )
        line = queries.insert_line(context=context['name'])
        queries.insert_user_line(user['id'], line['id'])

    variables = {
        'WAZO_WAIT_FOR_MOBILE': '1',
        'WAZO_VIDEO_ENABLED': '0',
        'WAZO_RING_TIME': '42',
    }
    recv_cmds = base_asset.agid.wake_mobile(user['uuid'], variables=variables)[1]

    assert recv_cmds['FAILURE'] is False
    assert re.fullmatch(
        (
            rf'Pushmobile,WAZO_DST_UUID: {user["uuid"]},'
            rf'WAZO_VIDEO_ENABLED: 0,WAZO_RING_TIME: 42,'
            rf'WAZO_TIMESTAMP: {DATETIME_REGEX},'
            rf'WAZO_DST_MOBILE_FALLBACK_ENABLED: 1,'
            rf'WAZO_DST_MOBILE_PHONE_NUMBER: 5551234567,'
            rf'WAZO_DST_LINE_CONTEXT: {context["name"]}'
        ),
        recv_cmds['EXEC UserEvent'],
    )


def test_wake_mobile_unknown_user(base_asset: BaseAssetLaunchingHelper) -> None:
    user_uuid = '00000000-0000-4000-8000-000000000404'
    variables = {
        'WAZO_WAIT_FOR_MOBILE': '1',
        'WAZO_VIDEO_ENABLED': '0',
        'WAZO_RING_TIME': '42',
    }
    recv_cmds = base_asset.agid.wake_mobile(user_uuid, variables=variables)[1]

    assert recv_cmds['FAILURE'] is False
    assert re.fullmatch(
        (
            rf'Pushmobile,WAZO_DST_UUID: {user_uuid},'
            rf'WAZO_VIDEO_ENABLED: 0,WAZO_RING_TIME: 42,'
            rf'WAZO_TIMESTAMP: {DATETIME_REGEX},'
            rf'WAZO_DST_MOBILE_FALLBACK_ENABLED: 0,'
            rf'WAZO_DST_MOBILE_PHONE_NUMBER: ,'
            rf'WAZO_DST_LINE_CONTEXT: '
        ),
        recv_cmds['EXEC UserEvent'],
    )


def test_check_vmbox_password_with_password(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        context = 'default'
        voicemail = queries.insert_voicemail(
            context=context, skipcheckpass='0', password='123'
        )

    recv_vars, recv_cmds = base_asset.agid.check_vmbox_password(
        voicemail['mailbox'], voicemail['context']
    )

    assert recv_vars['WAZO_VM_HAS_PASSWORD'] == 'True'


def test_check_vmbox_password_without_password(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        context = 'default'
        voicemail = queries.insert_voicemail(
            context=context, skipcheckpass='0', password=''
        )

    recv_vars, recv_cmds = base_asset.agid.check_vmbox_password(
        voicemail['mailbox'], voicemail['context']
    )

    assert recv_vars['WAZO_VM_HAS_PASSWORD'] == 'False'


def test_screen_blocklist_number_blocked(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        tenant = queries.insert_tenant(country='CA')
        user = queries.insert_user(tenant_uuid=tenant['uuid'])

    blocklist_number = '+1234567890'
    blocklist_number_uuid = str(uuid4())
    blocklist_number_label = 'bad number'
    base_asset.confd.expect_user_blocklist_number_lookup_match(
        user['uuid'],
        blocklist_number,
        blocklist_number_uuid,
        blocklist_number_label,
        tenant_uuid=tenant['uuid'],
    )

    recv_vars, recv_cmds = base_asset.agid.screen_blocklist(
        user['uuid'],
        variables={
            'CALLERID(num)': blocklist_number,
        },
    )

    assert recv_cmds['FAILURE'] is False
    assert recv_vars['WAZO_BLOCKED_NUMBER_UUID'] == blocklist_number_uuid


def test_screen_blocklist_number_not_blocked(base_asset: BaseAssetLaunchingHelper):
    with base_asset.db.queries() as queries:
        tenant = queries.insert_tenant(country='CA')
        user = queries.insert_user(tenant_uuid=tenant['uuid'])

    blocklist_number = '+1234567890'
    base_asset.confd.expect_user_blocklist_number_lookup_no_match(
        user['uuid'],
        blocklist_number,
        tenant_uuid=tenant['uuid'],
    )

    recv_vars, recv_cmds = base_asset.agid.screen_blocklist(
        user['uuid'],
        variables={
            'CALLERID(num)': blocklist_number,
        },
    )

    assert recv_cmds['FAILURE'] is False
    assert 'WAZO_BLOCKED_NUMBER_UUID' not in recv_vars
