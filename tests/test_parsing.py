from pathlib import Path
import pytest
from orbi.parsing import (CollectionError, soap_values, parse_devices, parse_info, parse_config, parse_traffic,
                          parse_uptime, parse_wan, parse_logs, extract_log_html, log_overlap, config_diff, counter_rate, safe_text)
FIXTURES = Path(__file__).parent / 'fixtures'

def test_namespaced_devices_custom_subnet_and_link_rate():
    values = soap_values((FIXTURES / 'devices.xml').read_bytes(), 'GetAttachDeviceResponse')
    result = parse_devices(values)
    assert result['complete']
    assert result['devices'][0]['ip'] == '172.16.4.20'
    assert result['devices'][0]['link_rate_mbps'] == 866
    assert result['devices'][0]['locally_administered_mac'] is True
    assert 'throughput' not in result['devices'][0]

@pytest.mark.parametrize('raw', ['', 'unknown', '3@1;172.16.0.2;A;02:00:00:00:00:01', '1@malformed', '1@1;172.16.0.2;A;bad'])
def test_bad_device_snapshot_is_not_empty_success(raw):
    with pytest.raises(CollectionError):
        parse_devices({'NewAttachDevice': raw})

def test_explicit_empty_devices():
    assert parse_devices({'NewAttachDevice': '0'}) == {'devices': [], 'complete': True}

@pytest.mark.parametrize('raw', [b'<html>login</html>', b'garbage', b'<!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><x>&e;</x>'])
def test_xml_fail_closed(raw):
    with pytest.raises(CollectionError):
        soap_values(raw, 'GetInfoResponse')

def test_only_explicit_invalid_action_is_unsupported():
    with pytest.raises(CollectionError, match='unsupported'):
        soap_values(b'<Envelope><Fault><faultstring>Invalid Action</faultstring></Fault></Envelope>', 'GetInfoResponse')
    with pytest.raises(CollectionError, match='soap_fault'):
        soap_values(b'<Envelope><Fault><faultstring>Not ready</faultstring></Fault></Envelope>', 'GetInfoResponse')

def test_login_uses_explicit_response_code_not_a_guessed_wrapper():
    assert soap_values(b'<Envelope><Body><ResponseCode>000</ResponseCode></Body></Envelope>', 'SOAPLoginResponse') == {}
    with pytest.raises(CollectionError, match='authentication_unconfirmed'):
        soap_values(b'<Envelope><Body><SOAPLoginResponse /></Body></Envelope>', 'SOAPLoginResponse')
    with pytest.raises(CollectionError, match='authentication_failed'):
        soap_values(b'<Envelope><Body><ResponseCode>401</ResponseCode></Body></Envelope>', 'SOAPLoginResponse')

def test_selected_fields_only_and_no_secret_dumps():
    assert parse_info({'ModelName': 'RBR40', 'Firmwareversion': 'V2.7.6.6', 'SerialNumber': 'DO_NOT_STORE', 'Password': 'DO_NOT_STORE'}) == {'model': 'RBR40', 'firmware': 'V2.7.6.6'}
    assert parse_config({'NewLANIP': '172.16.4.1', 'NewLANSubnet': '255.255.252.0', 'NewDHCPEnabled': '1', 'NewPassword': 'DO_NOT_STORE'}) == {'lan_ip': '172.16.4.1', 'lan_subnet': '255.255.252.0', 'dhcp_enabled': True}
    assert safe_text('Authorization: Basic SECRETVALUE') == '[sensitive text omitted]'

def test_config_missing_is_unknown_and_explicit_removal_is_diff():
    assert config_diff({'dhcp_enabled': True}, {}) == []
    assert config_diff({'dhcp_enabled': True}, {'dhcp_enabled': False}) == [{'field': 'dhcp_enabled', 'before': True, 'after': False}]
    assert config_diff({'port_mappings': [{'external_port': 8080}]}, {'port_mappings': []})[0]['after'] == []
    assert config_diff({'password': 'old'}, {'password': 'new'}) == []

def test_meter_missing_is_unknown_not_zero_and_never_rate():
    result = parse_traffic({'NewTodayUpload': '', 'NewTodayDownload': '1,234.50', 'NewMonthDownload': '5,000.5/80.2'})
    assert result['totals']['today_upload'] is None
    assert result['totals']['today_download'] == 1234.5
    assert result['totals']['month_download'] == 5000.5
    assert result['throughput'] is None
    with pytest.raises(CollectionError):
        parse_traffic({})

def test_uptime_and_wan():
    assert parse_uptime({'NewSysUpTime': '2 days, 03:04:05'})['uptime_seconds'] == 183845
    assert parse_uptime({'NewSysUpTime': '49:00:00'})['uptime_seconds'] == 176400
    assert parse_wan({'NewConnectionStatus': 'Connected'}) == {'wan_status': 'connected'}
    with pytest.raises(CollectionError):
        parse_wan({'NewConnectionStatus': 'garbage'})

def test_html_logs_timezone_and_duplicate_occurrences():
    records = parse_logs(extract_log_html((FIXTURES / 'logs.html').read_text()), 'America/New_York')
    assert len(records) == 3
    assert records[0] == records[1]
    assert records[0]['event_at'] == '2026-12-02T14:00:00+00:00'
    assert records[0]['kind'] == 'router_security_label'
    assert parse_logs('[Admin login] Wednesday, December 02, 2026 09:00:00')[0]['event_at'] is None

def test_dst_ambiguity_stays_unknown():
    record = parse_logs('[Admin login] Sunday, November 01, 2026 01:30:00', 'America/New_York')[0]
    assert record['event_at'] is None
    assert record['time_quality'] == 'dst_ambiguous'

def test_login_page_is_not_logs():
    with pytest.raises(CollectionError):
        extract_log_html('<html>Authentication required</html>')
    with pytest.raises(CollectionError):
        parse_logs('<html>Login</html>')

def test_ordered_overlap_preserves_repeated_new_events():
    assert log_overlap(['a', 'b'], ['b', 'b', 'c']) == (['b', 'c'], 'overlap')
    assert log_overlap(['a', 'a'], ['a', 'a']) == ([], 'identical_snapshot_ambiguous')
    assert log_overlap(['a'], ['c']) == (['c'], 'no_overlap_possible_gap')

def test_counter_rates_wrap_reset_reboot_gap_and_unknown():
    old = {'at': 100, 'bytes': 1000, 'epoch': 1}
    assert counter_rate(old, {'at': 102, 'bytes': 2000, 'epoch': 1}) == {'bps': 4000, 'reason': 'valid'}
    assert counter_rate(old, {'at': 102, 'bytes': 10, 'epoch': 1})['reason'] == 'counter_reset'
    assert counter_rate(old, {'at': 102, 'bytes': 2000, 'epoch': 2})['bps'] is None
    assert counter_rate(old, {'at': 1000, 'bytes': 2000, 'epoch': 1})['reason'] == 'sample_gap'
    assert counter_rate(old, {'at': 102, 'bytes': None, 'epoch': 1})['reason'] == 'missing_counter'
    assert counter_rate(old, {'at': 100, 'bytes': 1000, 'epoch': 1})['bps'] is None
    assert counter_rate(None, old)['reason'] == 'first_sample'
    assert counter_rate({'at': 0, 'bytes': 2**32 - 10, 'epoch': 1}, {'at': 2, 'bytes': 10, 'epoch': 1}, bits=32)['bps'] == 80
    assert counter_rate({'at': 0, 'bytes': 100, 'epoch': 1}, {'at': 2, 'bytes': 10, 'epoch': 1}, bits=32)['bps'] is None
