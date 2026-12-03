"""Headless Firefox QA against a temporary synthetic database. Never contacts the router."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.async_api import async_playwright, expect
from orbi.demo import seed_demo
from orbi.store import Store

ROOT = Path(__file__).resolve().parent.parent
URL = 'http://127.0.0.1:8841'

async def check(database):
    output = ROOT / '.local/qa'
    output.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.firefox.launch(headless=True)
        try:
            page = await browser.new_page(viewport={'width': 1440, 'height': 1100})
            errors, external = [], []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('request', lambda request: external.append(request.url) if not request.url.startswith(URL + '/') else None)
            await page.goto(URL)
            await expect(page.get_by_text('You’re exploring a simulated network.')).to_be_visible()
            await expect(page.get_by_text('Guest phone', exact=True).first).to_be_visible()
            await expect(page.get_by_text('Internet reachable', exact=True)).to_be_visible()
            await expect(page.get_by_text('Orbi WAN report: connected', exact=True)).to_be_visible()
            await page.screenshot(path=str(output / 'overview-desktop.png'), full_page=True, animations='disabled')
            await page.get_by_role('button', name='Devices', exact=True).click()
            await page.get_by_role('combobox', name='Device presence filter').select_option('listed')
            await expect(page.locator('tbody tr')).to_have_count(7)
            await page.get_by_role('combobox', name='Connection point filter').select_option('router')
            await expect(page.locator('tbody tr')).to_have_count(2)
            await expect(page.locator('.connection-point-cell strong')).to_have_text(['Orbi Router', 'Orbi Router'])
            await page.get_by_role('combobox', name='Connection point filter').select_option('02:00:00:00:01:01')
            await expect(page.locator('tbody tr')).to_have_count(3)
            await expect(page.locator('.connection-point-cell strong')).to_have_text(['Upstairs landing'] * 3)
            await page.get_by_role('combobox', name='Connection point filter').select_option('all')
            await page.get_by_role('combobox', name='Device presence filter').select_option('absent')
            await expect(page.locator('tbody tr')).to_have_count(1)
            await expect(page.locator('tbody tr')).to_contain_text('Tablet')
            await page.get_by_role('combobox', name='Device presence filter').select_option('all')
            await page.get_by_role('textbox', name='Search devices').fill('Studio')
            await expect(page.locator('tbody tr')).to_have_count(1)
            await page.get_by_role('button', name='Studio MacBook', exact=True).click()
            await expect(page.get_by_role('dialog')).to_be_visible()
            await expect(page.get_by_role('dialog').get_by_text('02:00:00:00:00:01', exact=False)).to_be_visible()
            await expect(page.get_by_role('dialog').get_by_text('MacBook Pro', exact=True)).to_be_visible()
            await expect(page.get_by_role('dialog').get_by_text('Reported by Orbi', exact=True)).to_be_visible()
            await expect(page.get_by_role('dialog').get_by_text('Wi-Fi · 5 GHz', exact=True)).to_be_visible()
            # A new collector snapshot must update an already-open dialog without
            # destroying an unsaved nickname. Only this temporary fixture DB changes.
            await page.get_by_role('textbox', name='Local nickname').fill('Unsaved nickname')
            store = Store(database, demo=True)
            try:
                snapshot = store.latest('devices')['data']
                absent = {**snapshot, 'devices': [d for d in snapshot['devices'] if d['mac'] != '02:00:00:00:00:01']}
                store.ingest('devices', absent, 'fixture')
                await expect(page.get_by_role('dialog').get_by_text('Not in latest list', exact=True)).to_be_visible(timeout=22000)
                await expect(page.locator('tbody tr')).to_contain_text('Not in snapshot')
                await expect(page.get_by_role('textbox', name='Local nickname')).to_have_value('Unsaved nickname')
                await expect(page.get_by_text('Disappeared from router list', exact=True)).to_be_visible()
                await expect(page.locator('.presence-metrics > div').nth(1)).to_contain_text('1')
                await page.get_by_role('combobox', name='Connection history period').select_option('168')
                await expect(page.locator('.presence-timeline .unknown').first).to_be_visible()
                await page.locator('.detail-dialog').evaluate('(el) => el.scrollTop = 0')
                await page.wait_for_timeout(250)
                await page.screenshot(path=str(output / 'connection-history-desktop.png'), full_page=True, animations='disabled')
            finally:
                store.ingest('devices', snapshot, 'fixture')
                store.close()
            await page.get_by_role('textbox', name='Local nickname').fill('Sean’s laptop')
            await page.get_by_role('button', name='Save nickname', exact=True).click()
            await expect(page.get_by_role('status')).to_have_text('Nickname saved locally.')
            await page.screenshot(path=str(output / 'device-nickname.png'), full_page=True, animations='disabled')
            await page.keyboard.press('Escape')
            await expect(page.get_by_role('dialog')).not_to_be_visible()
            await page.get_by_role('textbox', name='Search devices').fill('Sean’s')
            await expect(page.locator('tbody tr')).to_have_count(1)
            await expect(page.locator('tbody tr')).to_contain_text('Router: Studio MacBook')
            await page.reload()
            await page.get_by_role('textbox', name='Search devices').fill('Sean’s')
            await page.locator('tbody .device-name').click()
            await expect(page.get_by_role('textbox', name='Local nickname')).to_have_value('Sean’s laptop')
            await page.get_by_role('button', name='Remove nickname', exact=True).click()
            await expect(page.get_by_role('status')).to_have_text('Nickname removed. Using the router name.')
            await page.keyboard.press('Escape')
            await page.get_by_role('textbox', name='Search devices').fill('Studio')
            await expect(page.locator('tbody tr')).to_have_count(1)
            await expect(page.locator('tbody .device-name')).to_contain_text('Studio MacBook')
            await page.get_by_role('textbox', name='Search devices').fill('ZP100')
            await expect(page.locator('tbody tr')).to_have_count(1)
            await expect(page.locator('tbody tr')).to_contain_text('Smart Speaker')
            await page.get_by_role('button', name='Kitchen speaker', exact=True).click()
            await expect(page.get_by_role('dialog').get_by_text('ZonePlayer ZP100', exact=True)).to_be_visible()
            await expect(page.get_by_role('dialog').get_by_text('Wi-Fi · 2.4 GHz', exact=True)).to_be_visible()
            await page.screenshot(path=str(output / 'device-identification.png'), full_page=True, animations='disabled')
            await page.get_by_role('button', name='View identification evidence', exact=True).click()
            evidence = json.loads(await page.get_by_role('dialog').locator('pre').inner_text())
            assert evidence['router_details']['model'] == 'ZonePlayer ZP100'
            assert evidence['name'] == 'Kitchen speaker'
            assert 'devices' not in evidence, 'Identification evidence must show one device object'
            await expect(page.get_by_role('dialog').locator('pre')).not_to_contain_text('Studio MacBook')
            await page.keyboard.press('Escape')
            await page.get_by_role('textbox', name='Search devices').fill('Sonos')
            await expect(page.locator('tbody tr')).to_have_count(1)
            await page.get_by_role('textbox', name='Search devices').fill('2.4 GHz')
            await expect(page.locator('tbody tr')).to_have_count(2)
            await expect(page.locator('tbody .connection-tag')).to_have_text(['Wi-Fi · 2.4 GHz', 'Wi-Fi · 2.4 GHz'])
            await page.get_by_role('textbox', name='Search devices').fill('Home server')
            await page.locator('tbody .device-name').click()
            await expect(page.get_by_role('dialog').get_by_text('Wired', exact=True)).to_be_visible()
            await page.keyboard.press('Escape')
            await page.get_by_role('button', name='Events', exact=True).click()
            await expect(page.locator('.log-storage-note')).to_contain_text('Simulated log fixtures')
            await expect(page.locator('.log-category-counts')).to_contain_text('Router access')
            await page.get_by_role('combobox', name='Event collection period').select_option('168')
            await expect(page.get_by_role('img', name='Stored event counts over the selected collection period')).to_be_visible()
            await page.get_by_role('combobox', name='Event device').select_option('02:00:00:00:00:01')
            await expect(page.locator('.event')).to_have_count(1)
            await expect(page.locator('.event')).to_contain_text('IP address changed')
            await expect(page.locator('.event-address-change')).to_contain_text('172.16.0.23')
            await page.locator('.event').get_by_role('button', name='Studio MacBook', exact=True).click()
            await expect(page.get_by_role('region', name='Router events for this device')).to_contain_text('IP address changed')
            await page.get_by_role('button', name='All events for this device', exact=False).click()
            await expect(page.get_by_role('dialog')).not_to_be_visible()
            await expect(page.get_by_role('combobox', name='Event device')).to_have_value('02:00:00:00:00:01')
            await page.locator('.event-original summary').click()
            await expect(page.locator('.event-original p')).to_contain_text('[DHCP IP:')
            await page.locator('.event-original summary').click()
            await page.screenshot(path=str(output / 'event-journal-desktop.png'), full_page=True, animations='disabled')
            await page.set_viewport_size({'width': 390, 'height': 844})
            await page.screenshot(path=str(output / 'event-journal-mobile.png'), full_page=True, animations='disabled')
            assert not await page.evaluate('document.documentElement.scrollWidth > innerWidth'), 'Event journal viewport overflow'
            await page.set_viewport_size({'width': 1440, 'height': 1000})
            await page.get_by_role('combobox', name='Event device').select_option('')
            await page.get_by_role('textbox', name='Search events').fill('SYN/ACK')
            await expect(page.locator('.event')).to_have_count(1)
            await page.get_by_role('button', name='View observation', exact=True).click()
            await expect(page.get_by_role('dialog').get_by_text('SIMULATED FIXTURE', exact=True)).to_be_visible()
            await page.get_by_role('button', name='Close details').click()
            await page.get_by_role('textbox', name='Search events').fill('')
            await page.get_by_role('combobox', name='Event category').select_option('admin_connection')
            await expect(page.locator('.event')).to_have_count(2)
            await page.get_by_role('button', name='Configuration', exact=True).click()
            await expect(page.locator('.diff .before')).to_contain_text('255.255.255.0')
            await expect(page.locator('.diff .after')).to_contain_text('255.255.254.0')
            await page.get_by_role('button', name='Usage', exact=True).click()
            await expect(page.get_by_role('heading', name='Traffic Meter totals')).to_be_visible()
            await page.get_by_role('button', name='4h', exact=True).click()
            await expect(page.locator('.download-line')).to_be_visible()
            await page.get_by_role('button', name='Collector', exact=True).click()
            await expect(page.get_by_role('heading', name='Capability assessment')).to_be_visible()
            await expect(page.get_by_role('heading', name='Telegram device alerts')).to_be_visible()
            await page.get_by_role('button', name='Use dark theme').click()
            await expect(page.locator('html')).to_have_class('dark')
            await page.screenshot(path=str(output / 'collector-dark.png'), full_page=True, animations='disabled')
            await page.get_by_role('button', name='Use light theme').click()
            await page.get_by_role('button', name='Firmware', exact=True).click()
            await expect(page.get_by_role('heading', name='Firmware & support')).to_be_visible()
            await expect(page.locator('.firmware-card')).to_have_count(3)
            await expect(page.locator('.firmware-support strong')).to_have_text(['End of service'] * 3)
            await expect(page.locator('.firmware-card > .badge')).to_have_text(['Matches latest release'] * 3)
            await expect(page.get_by_text('Simulated catalog and devices. No public requests.')).to_be_visible()
            await page.screenshot(path=str(output / 'firmware-desktop.png'), full_page=True, animations='disabled')
            await page.locator('.firmware-card').filter(has_text='Upstairs landing').get_by_role('button', name='Installed-version evidence').click()
            firmware_evidence = json.loads(await page.get_by_role('dialog').locator('pre').inner_text())
            assert firmware_evidence['model'] == 'RBW30' and firmware_evidence['name'] == 'Upstairs landing'
            assert 'satellites' not in firmware_evidence
            await page.keyboard.press('Escape')
            await page.locator('.firmware-card').first.get_by_role('button', name='Catalog evidence').click()
            catalog_evidence = json.loads(await page.get_by_role('dialog').locator('pre').inner_text())
            assert catalog_evidence['latest_version'] == 'V2.7.6.6'
            await page.keyboard.press('Escape')
            await page.get_by_role('button', name='Use dark theme').click()
            await page.screenshot(path=str(output / 'firmware-dark.png'), full_page=True, animations='disabled')
            await page.get_by_role('button', name='Use light theme').click()
            await page.set_viewport_size({'width': 390, 'height': 844})
            await page.screenshot(path=str(output / 'firmware-mobile.png'), full_page=True, animations='disabled')
            assert not await page.evaluate('document.documentElement.scrollWidth > innerWidth'), 'Firmware viewport overflow'
            await page.set_viewport_size({'width': 1440, 'height': 1100})
            await page.get_by_role('button', name='Satellites', exact=True).click()
            await expect(page.locator('.satellite-card')).to_have_count(2)
            await expect(page.locator('.satellite-card').first).to_contain_text('RBW30')
            await expect(page.locator('.backhaul-report strong')).to_have_text(['Good', 'Good'])
            await expect(page.get_by_role('region', name='Devices by connection point')).to_contain_text('Complete report')
            await expect(page.locator('.mesh-client-grid .mesh-client-group')).to_have_count(3)
            await expect(page.locator('.mesh-client-grid .attached-client')).to_have_count(7)
            router_clients = page.locator('.mesh-client-group').filter(has=page.get_by_role('heading', name='Orbi Router', exact=True))
            await expect(router_clients).to_contain_text('2 devices')
            await router_clients.locator('.attached-client').filter(has_text='Kitchen speaker').click()
            await expect(page.get_by_role('region', name='Latest device report')).to_contain_text('Connected to: Orbi Router')
            await page.get_by_role('button', name='View latest device report', exact=True).click()
            connection_evidence = json.loads(await page.get_by_role('dialog').locator('pre').inner_text())
            assert connection_evidence['connected_orbi_mac'] == '02:00:00:00:01:00'
            assert connection_evidence['name'] == 'Kitchen speaker'
            await page.keyboard.press('Escape')
            await page.screenshot(path=str(output / 'satellites-desktop.png'), full_page=True, animations='disabled')
            await page.get_by_role('button', name='Use dark theme').click()
            await page.screenshot(path=str(output / 'satellites-dark.png'), full_page=True, animations='disabled')
            await page.get_by_role('button', name='Use light theme').click()
            await page.set_viewport_size({'width': 390, 'height': 844})
            await page.screenshot(path=str(output / 'satellites-mobile.png'), full_page=True, animations='disabled')
            assert not await page.evaluate('document.documentElement.scrollWidth > innerWidth'), 'Satellite viewport overflow'
            await page.locator('.satellite-card').filter(has_text='Garden room').get_by_role('button', name='Details & connection history').click()
            await expect(page.get_by_role('heading', name='Connection history', exact=True)).to_be_visible()
            await expect(page.locator('.presence-metrics > div').first).to_contain_text('1')
            await expect(page.locator('.presence-metrics > div').nth(1)).to_contain_text('1')
            assert not await page.locator('.detail-dialog').evaluate('(el) => el.scrollWidth > el.clientWidth'), 'Satellite dialog overflow'
            await page.get_by_role('button', name='View satellite evidence', exact=True).click()
            satellite_evidence = json.loads(await page.get_by_role('dialog').locator('pre').inner_text())
            assert satellite_evidence['name'] == 'Garden room' and 'satellites' not in satellite_evidence
            await expect(page.get_by_role('dialog').locator('pre')).not_to_contain_text('Upstairs landing')
            await page.keyboard.press('Escape')
            await page.set_viewport_size({'width': 1440, 'height': 1000})
            await page.get_by_role('button', name='Overview', exact=True).click()
            await page.set_viewport_size({'width': 390, 'height': 844})
            await page.screenshot(path=str(output / 'overview-mobile.png'), full_page=True, animations='disabled')
            assert not await page.evaluate('document.documentElement.scrollWidth > innerWidth'), 'Mobile viewport overflow'
            await page.get_by_role('button', name='Devices', exact=True).click()
            await expect(page.get_by_role('heading', name='Device inventory')).to_be_visible()
            assert not await page.evaluate('document.documentElement.scrollWidth > innerWidth'), 'Device table must scroll in its container'
            await page.get_by_role('textbox', name='Search devices').fill('Studio')
            await page.locator('tbody .device-name').click()
            await expect(page.get_by_role('heading', name='Connection history', exact=True)).to_be_visible()
            await page.wait_for_timeout(250)
            await page.screenshot(path=str(output / 'connection-history-mobile.png'), full_page=True, animations='disabled')
            assert not await page.locator('.detail-dialog').evaluate('(el) => el.scrollWidth > el.clientWidth'), 'History dialog overflow'
            await page.locator('.connection-changes').get_by_role('button', name='View report', exact=True).first.click()
            await expect(page.get_by_role('dialog').get_by_text('SIMULATED FIXTURE', exact=True)).to_be_visible()
            assert not errors, errors
            assert not external, 'Unexpected external browser requests'
            print('Firefox QA passed: eight views, firmware/support and scoped evidence, node groups and connection-point filters, client drilldown and scoped evidence, presence filters, live history refresh with nickname draft preserved, history periods and evidence, nickname save/search/reload/remove, events, config, charts, theme, 390px mobile; no JS errors or external requests.')
        finally:
            await browser.close()

def main():
    os.chdir(ROOT)
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix='orbi-ui-fixtures-') as temp:
        db = Path(temp) / 'demo.sqlite3'
        seed_demo(db)
        env = dict(os.environ, ORBI_DEMO='1', ORBI_DATABASE=str(db), ORBI_CONFIG=str(Path(temp) / 'no-live-config.toml'))
        process = subprocess.Popen([sys.executable, '-m', 'orbi.cli', 'serve', '--port', '8841'], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            for _ in range(50):
                if process.poll() is not None:
                    raise RuntimeError('QA server did not start; check whether port 8841 is occupied')
                try:
                    with urlopen(URL + '/api/overview', timeout=.5) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(.1)
            else:
                raise RuntimeError('QA server readiness timeout')
            asyncio.run(check(db))
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

if __name__ == '__main__':
    main()
