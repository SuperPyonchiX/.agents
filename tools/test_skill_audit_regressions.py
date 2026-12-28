"""監査で見つけた誤合格・途中失敗の回帰検査。外部通信は全てモック。

リポジトリ直下で python tools/test_skill_audit_regressions.py を実行する。
標準ライブラリのみ。終了コード0=全件成功、1=テスト失敗。
"""
import argparse
import contextlib
import datetime
import importlib.util
import http.client
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'skills' / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


trace = load('trace', 'nextdesign-cpp14-implementation/scripts/check_traceability.py')
audit = load('audit', 'skill-portfolio-audit/scripts/audit_skills.py')
claude = load('ask_claude', 'second-opinion/scripts/ask_claude.py')
agy = load('ask_antigravity', 'second-opinion/scripts/ask_antigravity.py')
codex = load('ask_codex', 'second-opinion/scripts/ask_codex.py')
history = load('extract_history', 'session-history-mining/scripts/extract_history.py')
sys.path.insert(0, str(ROOT / 'skills/notion-api/scripts'))
import notion_page as notion
import notion_md
import notion_grep
recalc = load('recalc_check', 'operate-excel/scripts/recalc_check.py')
EXCEL = ROOT/'skills/operate-excel'
HAS_OPENPYXL = importlib.util.find_spec('openpyxl') is not None
PPT = ROOT/'skills/operate-powerpoint'
HAS_PPTX = importlib.util.find_spec('pptx') is not None
WORD = ROOT/'skills/operate-word'
HAS_DOCX = importlib.util.find_spec('docx') is not None
PDF = ROOT/'skills/operate-pdf'
HAS_PYPDF = importlib.util.find_spec('pypdf') is not None
HAS_PDFIUM = importlib.util.find_spec('pypdfium2') is not None and importlib.util.find_spec('PIL') is not None
DRAWIO = ROOT/'skills/drawio-diagram'
SLIDES = ROOT/'skills/visual-pptx-slides'
mermaid_check = load('check_mermaid', 'markdown-doc/scripts/check_mermaid.py')
layout_check = load('check_layout', 'drawio-diagram/scripts/check_layout.py')


class TemporaryCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)

    def file(self, name, text):
        p = self.folder / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')
        return p

    def run_ledger(self, skill, script, text, expected, diagnostic=None):
        p = self.file('ledger.md', text)
        result = subprocess.run([sys.executable, str(ROOT/'skills'/skill/'scripts'/script), str(p)],
                                capture_output=True, text=True, encoding='utf-8',
                                env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        self.assertNotIn('Traceback', result.stderr)
        if expected == 1:
            self.assertIn('ERROR', result.stdout)
        if diagnostic:
            self.assertIn(diagnostic, result.stdout)
        return result.stdout


class LedgerTests(TemporaryCase):
    def test_review_missing_reason_column(self):
        self.run_ledger('cpp14-code-review', 'check_review_log.py',
                        '| ID | 状態 |\n|---|---|\n| R-01 | accepted |\n', 1, '必須の対応/理由列がない')

    def test_review_valid_and_duplicate(self):
        text = '| ID | 状態 | 対応/理由 |\n|---|---|---|\n| R-01 | accepted | 了承済み |\n'
        self.run_ledger('cpp14-code-review', 'check_review_log.py', text, 0)
        self.run_ledger('cpp14-code-review', 'check_review_log.py', text + '| R-01 | fixed | 修正済み |\n', 1, '重複')

    def test_review_short_row_after_valid(self):
        text = '| ID | 状態 | 対応/理由 |\n|---|---|---|\n| R-01 | fixed | 修正済 |\n| R-02 | open |\n'
        self.run_ledger('cpp14-code-review', 'check_review_log.py', text, 1, '列数が見出しと一致しない')

    def test_defect_missing_columns(self):
        self.run_ledger('cpp14-defect-analysis', 'check_defect_log.py',
                        '| ID | 状態 |\n|---|---|\n| H-01 | confirmed |\n', 1, '必須列がない')

    def test_defect_valid_and_missing_result(self):
        text = '| ID | 状態 | 検証方法 | 検証結果 |\n|---|---|---|---|\n| H-01 | confirmed | ログ観測 | 再現 |\n'
        self.run_ledger('cpp14-defect-analysis', 'check_defect_log.py', text, 0)
        self.run_ledger('cpp14-defect-analysis', 'check_defect_log.py', text.replace('再現', ''), 1, '検証結果が空')

    def test_trace_statuses(self):
        for status, valid in [('fixed', True), ('accepted', True), ('opne', False),
                              ('逸脱承認待ち', False), ('pending', False), ('open', False)]:
            with self.subTest(status=status):
                p = self.file('trace.md', '| ID | 状態 |\n|---|---|\n| R-01 | ' + status + ' |\n')
                rep = trace.Report()
                counts = trace.check_review_log(p, rep)
                self.assertEqual(not rep.errors, valid, rep.errors)
                self.assertEqual(counts['closed'], int(valid))

    def test_trace_empty_or_duplicate(self):
        for rows in ['', '| R-01 | fixed |\n| R-01 | fixed |\n']:
            p = self.file('trace.md', '| ID | 状態 |\n|---|---|\n' + rows)
            rep = trace.Report()
            trace.check_review_log(p, rep)
            self.assertTrue(rep.errors)

    def test_ui_short_row_after_valid(self):
        valid = '| UI-001 | 指摘 | 対象 | 前 | 変更 | 後 | before.png | after.png | 1 | deferred | 利用者が保留 |\n'
        self.run_ledger('ui-visual-verify', 'check_ui_ledger.py', valid, 0)
        self.run_ledger('ui-visual-verify', 'check_ui_ledger.py', valid + '| UI-002 | open |\n', 1, '列数が不正')
        self.run_ledger('ui-visual-verify', 'check_ui_ledger.py', valid + valid, 1, 'IDが重複')

    def test_ui_closed_requires_evidence(self):
        text = '| UI-001 | 指摘 | 対象 | 前 | 変更 | 120px | before.png | after.png | 1 | closed | 確認済 |\n'
        self.run_ledger('ui-visual-verify', 'check_ui_ledger.py', text, 1)
        self.file('after.png', 'fixture')
        self.run_ledger('ui-visual-verify', 'check_ui_ledger.py', text, 0)


class AuditTests(TemporaryCase):
    def test_warning_count_summary_and_full_output(self):
        validator = self.file('validator.py', "print('WARN   first: detail')\n" +
                              "print('\\n'.join('OK detail' for _ in range(10)))\nprint('ERROR 0 件 / WARN 1 件')\n")
        result = audit.run_validator(str(validator), str(self.folder), ['demo'])['demo']
        self.assertEqual((result['errors'], result['warns'], result['exit_code']), (0, 1, 0))
        self.assertTrue(result['output'][0].startswith('WARN'))
        self.assertGreater(len(result['output']), 6)

    def test_warning_is_aggregated_even_exit_zero(self):
        skills = self.folder/'skills'
        self.file('skills/demo/SKILL.md', '---\nname: demo\ndescription: 調査するときに使う。\n---\n')
        validator = self.file('validator.py', "print('WARN   example: missing reference')\nprint('ERROR 0 件 / WARN 1 件')\n")
        output = self.folder/'out.json'
        with contextlib.redirect_stdout(io.StringIO()):
            code = audit.main([str(skills), '--validator', str(validator), '-o', str(output)])
        result = json.loads(output.read_text(encoding='utf-8'))
        self.assertEqual(code, 0)
        self.assertEqual(len(result['warns']), 1)
        self.assertEqual(result['validation']['demo']['errors'], 0)

    def test_content_hash_and_deletion_resume(self):
        skills = self.folder/'skills'
        self.file('skills/demo/SKILL.md', '---\nname: demo\ndescription: 調査するときに使う。\n---\n')
        doc = self.file('skills/demo/references/info.md', 'before')
        removed = self.file('skills/demo/references/removed.md', 'delete me')
        self.file('skills/demo/local/secret.txt', 'do not hash')
        old = audit.fingerprint(str(skills), ['demo'])
        self.assertFalse(any('/local/' in x for x in old))
        stamp = doc.stat().st_mtime_ns
        doc.write_text('after!', encoding='utf-8')
        os.utime(doc, ns=(stamp, stamp))
        removed.unlink()
        previous = self.file('old.json', json.dumps({'fingerprints': old}))
        output = self.folder/'new.json'
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(audit.main([str(skills), '--compare', str(previous), '-o', str(output)]), 0)
        changed = json.loads(output.read_text(encoding='utf-8'))['changed_files']
        self.assertEqual(changed, ['demo/references/info.md', 'demo/references/removed.md'])


class NotionTests(TemporaryCase):
    def args(self, count=201):
        return argparse.Namespace(properties='{}', blocks=json.dumps([{'type': 'paragraph'}]*count),
                                  data_source_id='fake', icon=None, progress=str(self.folder/'progress.json'))

    def invoke(self, method, args, fake):
        stdout, stderr = io.StringIO(), io.StringIO()
        code = 0
        with patch.object(notion, 'request', side_effect=fake) as req, \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            try:
                method(args)
            except SystemExit as exc:
                code = exc.code
        raw = stdout.getvalue()
        return code, json.loads(raw) if raw else None, req.call_args_list

    def test_create_three_batches_success(self):
        sizes = []
        def fake(method, path, payload):
            sizes.append(len(payload['children']))
            return {'id': 'page', 'url': 'https://example.invalid/page'}
        code, result, calls = self.invoke(notion.cmd_create, self.args(), fake)
        self.assertEqual((code, result['status'], result['confirmed_blocks']), (0, 'complete', 202))
        self.assertEqual(sizes, [100, 100, 2])
        self.assertEqual(len(calls), 3)

    def test_partial_create_preserves_id_and_confirmed_progress(self):
        counter = 0
        def fake(method, path, payload):
            nonlocal counter
            counter += 1
            if counter == 3:
                raise SystemExit(1)
            return {'id': 'page', 'url': 'https://example.invalid/page'}
        code, result, calls = self.invoke(notion.cmd_create, self.args(), fake)
        self.assertEqual(code, 3)
        self.assertEqual((result['id'], result['confirmed_blocks'], result['pending_blocks']), ('page', 200, 2))
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(json.loads((self.folder/'progress.json').read_text(encoding='utf-8')), result)
        self.assertEqual(len(calls), 3)  # 不明のバッチを自動再送しない

    def test_create_first_patch_failure_preserves_created_id(self):
        def fake(method, path, payload):
            if method == 'PATCH':
                saved = json.loads((self.folder/'progress.json').read_text(encoding='utf-8'))
                self.assertEqual(saved['id'], 'page')
                raise OSError('timeout')
            return {'id': 'page'}
        code, result, _ = self.invoke(notion.cmd_create, self.args(101), fake)
        self.assertEqual((code, result['confirmed_blocks'], result['id']), (3, 100, 'page'))

    def test_post_response_unknown_does_not_retry(self):
        code, result, calls = self.invoke(notion.cmd_create, self.args(0), OSError('timeout'))
        self.assertEqual((code, result['status'], result['id']), (3, 'unknown', None))
        self.assertEqual(len(calls), 1)

    def test_missing_token_keeps_input_error(self):
        code, result, _ = self.invoke(notion.cmd_create, self.args(0), SystemExit(2))
        self.assertEqual((code, result), (2, None))

    def test_unreadable_post_response_is_unknown(self):
        for fake in [ValueError('invalid response JSON'), http.client.IncompleteRead(b'partial'), lambda *a: {}]:
            code, result, calls = self.invoke(notion.cmd_create, self.args(0), fake)
            self.assertEqual((code, result['status']), (3, 'unknown'))
            self.assertEqual(len(calls), 1)

    def test_http_exception_during_patch_preserves_id(self):
        def fake(method, path, payload):
            if method == 'PATCH':
                raise http.client.BadStatusLine('broken HTTP response')
            return {'id': 'page'}
        code, result, calls = self.invoke(notion.cmd_create, self.args(101), fake)
        self.assertEqual((code, result['status'], result['id']), (3, 'partial', 'page'))
        self.assertEqual(len(calls), 2)

    def test_interrupt_leaves_recoverable_progress(self):
        def fake(method, path, payload):
            if method == 'PATCH':
                raise KeyboardInterrupt()
            return {'id': 'page'}
        with self.assertRaises(KeyboardInterrupt):
            self.invoke(notion.cmd_create, self.args(101), fake)
        saved = json.loads((self.folder/'progress.json').read_text(encoding='utf-8'))
        self.assertEqual((saved['status'], saved['id'], saved['confirmed_blocks'], saved['pending_blocks']),
                         ('sending', 'page', 100, 2))

    def test_progress_unwritable_stops_before_post(self):
        args = self.args()
        args.progress = str(self.folder/'missing'/'state.json')
        code, result, calls = self.invoke(notion.cmd_create, args, AssertionError('no request expected'))
        self.assertEqual((code, result, len(calls)), (2, None, 0))

    def test_progress_write_fails_after_post_id_still_returned(self):
        def fake(method, path, payload):
            return {'id': 'page'}
        real_save = notion.save_progress
        def save(args, state):
            if state['id']:
                raise OSError('disk full')
            real_save(args, state)
        with patch.object(notion, 'save_progress', side_effect=save):
            code, result, calls = self.invoke(notion.cmd_create, self.args(0), fake)
        self.assertEqual((code, result['id'], result['confirmed_blocks']), (3, 'page', 1))
        self.assertEqual(len(calls), 1)

    def test_append_mismatch_prevents_write(self):
        args = self.args(2)
        args.page_id, args.expected_count = 'page', 99
        code, result, calls = self.invoke(notion.cmd_append, args, lambda *a: {'results': [1]*100, 'has_more': False})
        self.assertEqual((code, result, len(calls)), (2, None, 1))
        self.assertEqual(calls[0].args[0], 'GET')

    def test_append_reads_all_pages_then_sends_only_missing(self):
        args = self.args(2)
        args.page_id, args.expected_count = 'page', 101
        responses = iter([{'results': [1]*100, 'has_more': True, 'next_cursor': 'next'},
                          {'results': [1], 'has_more': False}, {}])
        code, result, calls = self.invoke(notion.cmd_append, args, lambda *a: next(responses))
        self.assertEqual((code, result['confirmed_blocks']), (0, 103))
        self.assertEqual([call.args[0] for call in calls], ['GET', 'GET', 'PATCH'])
        self.assertEqual(len(calls[-1].args[2]['children']), 2)


class ClaudeTests(TemporaryCase):
    def test_normal_tools_and_no_delegation(self):
        cmd = claude.build_command('claude')
        for option in ['--tools', '--safe-mode', '--strict-mcp-config', '--disable-slash-commands', '--permission-mode', '--system-prompt']:
            self.assertNotIn(option, cmd)
        self.assertEqual(cmd[cmd.index('--disallowedTools')+1], 'Agent,Task')
        self.assertIn('別の生成AIへの相談', cmd[cmd.index('--append-system-prompt')+1])

    def test_success_and_cli_error(self):
        q = self.file('q.md', '根拠を示して検討してください。')
        out = self.folder/'answer.md'
        for success in [True, False]:
            with self.subTest(success=success):
                response = subprocess.CompletedProcess([], 0, json.dumps({'result': '独立した回答', 'is_error': not success}), '')
                with patch.object(claude.shutil, 'which', return_value='claude'), \
                        patch.object(claude.subprocess, 'run', return_value=response) as run, \
                        contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    code = claude.main(['--prompt-file', str(q), '--out', str(out), '--cd', str(self.folder)])
                self.assertEqual(code, 0 if success else 1)
                self.assertEqual(Path(run.call_args.kwargs['cwd']), self.folder)
                if success:
                    self.assertEqual(out.read_text(encoding='utf-8').strip(), '独立した回答')


class AntigravityTests(TemporaryCase):
    def test_command_is_headless_without_skip_permissions(self):
        cmd = agy.build_command('agy', 600)
        self.assertEqual(cmd[1], '-p')
        self.assertIn('--disable-slash-commands', cmd)
        self.assertEqual(cmd[cmd.index('--output-format')+1], 'json')
        self.assertNotIn('--dangerously-skip-permissions', cmd)
        self.assertIn('別の生成AIへの相談', cmd[2])

    def test_runs_on_copy_and_keeps_original(self):
        src = self.folder/'src'
        self.file('src/a.txt', '元の内容')
        self.file('src/.git/HEAD', 'ref')
        q = self.file('q.md', '根拠を示して検討してください。')
        out = self.folder/'answer.md'
        for status in ['SUCCESS', 'ERROR']:
            with self.subTest(status=status):
                def fake_run(cmd, **kwargs):
                    ws = Path(kwargs['cwd'])
                    self.assertNotEqual(ws, src)
                    self.assertFalse((ws/'.git').exists())
                    self.assertIn('根拠を示して', (ws/agy.QUESTION_NAME).read_text(encoding='utf-8'))
                    (ws/'a.txt').write_text('書き換え', encoding='utf-8')
                    return subprocess.CompletedProcess(cmd, 0, json.dumps({'status': status, 'response': '独立した回答'}), '')
                with patch.object(agy.shutil, 'which', return_value='agy'), \
                        patch.object(agy.subprocess, 'run', side_effect=fake_run), \
                        contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    code = agy.main(['--prompt-file', str(q), '--out', str(out), '--cd', str(src)])
                self.assertEqual(code, 0 if status == 'SUCCESS' else 1)
                self.assertEqual((src/'a.txt').read_text(encoding='utf-8'), '元の内容')
                self.assertEqual(out.exists(), status == 'SUCCESS')

    def test_timeout_is_reported_as_timeout(self):
        self.file('src/a.txt', 'x')
        q = self.file('q.md', '質問')
        err = io.StringIO()
        with patch.object(agy.shutil, 'which', return_value='agy'), \
                patch.object(agy.subprocess, 'run', side_effect=subprocess.TimeoutExpired('agy', 660)), \
                contextlib.redirect_stderr(err):
            code = agy.main(['--prompt-file', str(q), '--out', str(self.folder/'a.md'), '--cd', str(self.folder/'src'),
                             '--timeout', '600'])
        self.assertEqual(code, 1)
        self.assertTrue(err.getvalue().startswith('タイムアウト: 600秒'))

    def test_missing_cli(self):
        q = self.file('q.md', '質問')
        with patch.object(agy.shutil, 'which', return_value=None), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(agy.main(['--prompt-file', str(q), '--out', str(self.folder/'a.md')]), 2)


class ConsoleEncodingTests(unittest.TestCase):
    """PowerShell はパイプの出力をコンソール出力コードページで読むので、それに合わせて書く。"""
    TEXT = '回答保存: C:\\テスト\\a0.md'

    def write(self, module, cp, env=None, start='utf-8'):
        streams = [io.TextIOWrapper(io.BytesIO(), encoding=start) for _ in range(2)]
        windll = type('W', (), {'kernel32': type('K', (), {'GetConsoleOutputCP': staticmethod(lambda: cp)})})
        with patch.object(module.sys, 'platform', 'win32'), patch.dict(os.environ, env or {}, clear=True), \
                patch('ctypes.windll', windll, create=True), \
                patch.object(module.sys, 'stdout', streams[0]), patch.object(module.sys, 'stderr', streams[1]):
            module.match_console_encoding()
        for stream in streams:
            stream.write(self.TEXT + '\U0001F600')
            stream.flush()
        return [(stream.encoding, stream.buffer.getvalue()) for stream in streams]

    def test_follows_console_code_page(self):
        for module in [agy, claude, codex]:
            for cp, expected in [(932, 'cp932'), (65001, 'utf-8')]:
                with self.subTest(module=module.__name__, cp=cp):
                    for encoding, data in self.write(module, cp):
                        self.assertEqual(encoding, expected)
                        # cp932 で表せない文字は落とさず \\U... で残す
                        self.assertTrue(data.decode(expected).startswith(self.TEXT))

    def test_respects_pythonioencoding_and_missing_console(self):
        for module in [agy, claude, codex]:
            with self.subTest(module=module.__name__):
                self.assertEqual(self.write(module, 932, {'PYTHONIOENCODING': 'utf-8'})[0][0], 'utf-8')
                self.assertEqual(self.write(module, 0, start='cp932')[0][0], 'cp932')


class HistoryMiningTests(TemporaryCase):
    """Antigravity CLI の履歴から人の発話だけを拾う。second-opinion の自動相談は数えない。"""

    def transcript(self, cid, rows, full=None):
        logs = self.folder/'agy'/'brain'/cid/'.system_generated'/'logs'
        logs.mkdir(parents=True)
        (logs/'transcript.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')
        if full:
            (logs/'transcript_full.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in full), encoding='utf-8')

    def user(self, text, when, **extra):
        return dict({'step_index': 0, 'source': 'USER_EXPLICIT', 'type': 'USER_INPUT', 'created_at': when,
                     'content': '<USER_REQUEST>\n%s\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\nThe current local time is: x\n</ADDITIONAL_METADATA>' % text}, **extra)

    def test_reads_user_requests_and_skips_automated_consults(self):
        import datetime as dt
        import sqlite3
        now = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        root = self.folder/'agy'
        self.transcript('human', [self.user('図の線がまた崩れてる', now),
                                  {'step_index': 1, 'source': 'MODEL', 'type': 'PLANNER_RESPONSE', 'content': '直します'}])
        self.transcript('cut', [self.user('切り詰め', now, truncated_fields=['content'])],
                        full=[self.user('切り詰められる前の全文', now)])
        self.transcript('consult', [self.user('何でも', now)])
        self.transcript('prefix', [self.user(history.AGY_AUTOMATED_PREFIX + 'ワークスペース直下の質問', now)])
        self.transcript('old', [self.user('古い発話', '2000-01-01T00:00:00Z')])
        con = sqlite3.connect(str(root/'conversation_summaries.db'))
        con.execute('CREATE TABLE conversation_summaries (conversation_id text, workspace_uris text)')
        con.executemany('INSERT INTO conversation_summaries VALUES (?, ?)', [
            ('human', '["file:///D:/Users/me/proj%20a"]'),
            ('consult', '["file:///D:/Temp/second-opinion-agy-abc/workspace"]')])
        con.commit()
        con.close()
        since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30)
        rows, headless = history.read_antigravity(str(root), since)
        got = {p['session']: p for p in rows}
        self.assertEqual(headless, 0)   # history.jsonl が無ければ -p 実行の絞り込みはしない
        self.assertEqual(sorted(got), ['cut', 'human'])
        self.assertEqual(got['human']['text'], '図の線がまた崩れてる')
        self.assertEqual(got['human']['project'], 'D:/Users/me/proj a')
        self.assertEqual(got['cut']['text'], '切り詰められる前の全文')
        self.assertEqual(got['cut']['project'], '?')

    def test_skips_headless_runs_when_history_lists_interactive_conversations(self):
        import datetime as dt
        now = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        root = self.folder/'agy'
        self.transcript('chat', [self.user('対話で頼んだこと', now)])
        self.transcript('delegated', [self.user('あなたは実装担当です。', now)])
        (root/'history.jsonl').write_text(json.dumps({'display': '/model', 'conversationId': 'chat'}) + '\n', encoding='utf-8')
        since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30)
        rows, headless = history.read_antigravity(str(root), since)
        self.assertEqual([p['session'] for p in rows], ['chat'])
        self.assertEqual(headless, 1)
        rows, headless = history.read_antigravity(str(root), since, include_headless=True)
        self.assertEqual(sorted(p['session'] for p in rows), ['chat', 'delegated'])

    def test_antigravity_dir_without_brain_is_usage_error(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(history.main(['--antigravity-dir', str(self.folder)]), 2)


class ClaudeProjectsHistoryTests(TemporaryCase):
    """Claude Code の会話ログ（~/.claude/projects）から人の発話だけを拾う。"""

    def log(self, proj, session, rows):
        p = self.folder/'projects'/proj/(session + '.jsonl')
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows) + '{壊れた行\n', encoding='utf-8')

    def user(self, content, entrypoint='claude-desktop', cwd='C:/proj', **extra):
        import datetime as dt
        now = dt.datetime.now(dt.timezone.utc).isoformat().replace('+00:00', 'Z')
        return dict({'type': 'user', 'timestamp': now, 'cwd': cwd, 'entrypoint': entrypoint,
                     'message': {'role': 'user', 'content': content}}, **extra)

    def test_reads_desktop_and_thread_messages_and_skips_automation(self):
        import datetime as dt
        wake = ('<wake reason="mention"><project><message trigger="true" from="human" trust="principal" '
                'author="K" id="m1">見直しはやってみて</message></project></wake>')
        relay = ('<coordinator-relay><relay from="coordinator"><cited id="c1" author="coordinator">私のまとめ</cited>'
                 '<cited id="c2" author="user" name="K">消して</cited><note>コーディネーターの言葉</note></relay></coordinator-relay>')
        self.log('C--proj', 'desk', [
            self.user('図の線がまた崩れてる'),
            self.user([{'type': 'text', 'text': '<ide_opened_file>a.md を開いた</ide_opened_file> PR作って'},
                       {'type': 'image', 'source': {}}]),
            self.user(wake), self.user(relay),
            self.user([{'type': 'tool_result', 'content': 'ok'}]),
            self.user('<task-notification>done</task-notification>'),
            self.user('サブエージェントへの依頼', isSidechain=True),
            self.user('Base directory for this skill', isMeta=True),
            {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': '直します'}]}},
        ])
        self.log('D--eval', 'sdk', [self.user('Remotion で書いて', entrypoint='sdk-cli')])
        self.log('D--Temp-x', 'scratch', [self.user('自動の依頼', cwd='D:/Temp/claude/s/1/scratchpad/wb')])
        self.log('C--proj-runs', 'spawned', [{'type': 'derived-from', 'v': 1, 'sessions': [{'via': 'subprocess'}]},
                                            self.user('評価の依頼文')])
        self.log('C--proj', 'launched', [{'type': 'derived-from', 'v': 1, 'sessions': [{'via': 'launch'}]},
                                         self.user('スレッドで頼んだこと')])
        since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30)
        rows, skipped = history.read_claude_projects(str(self.folder/'projects'), since)
        rows.sort(key=lambda r: (r['session'] != 'desk', r['time']))
        self.assertEqual([r['text'] for r in rows], ['図の線がまた崩れてる', 'PR作って', '見直しはやってみて', '消して', 'スレッドで頼んだこと'])
        self.assertTrue(rows[1]['image'])
        self.assertEqual({r['project'] for r in rows}, {'C:/proj'})
        self.assertEqual(skipped, 3)

    def test_main_accepts_claude_projects_and_reports_exclusions(self):
        self.log('C--proj', 'desk', [self.user('スライドを直して')])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = history.main(['--claude-projects', str(self.folder/'projects'), '-o', str(self.folder/'s.json')])
        self.assertEqual(code, 0)
        summary = json.loads((self.folder/'s.json').read_text(encoding='utf-8'))
        self.assertEqual(summary['total_prompts'], 1)
        self.assertEqual(summary['excluded'], {'claude_projects_automated_sessions': 0})
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(history.main(['--claude-projects', str(self.folder/'nothing')]), 2)


class CodexHistoryTests(TemporaryCase):
    """Codex の 2026 年の履歴（item_completed の UserMessage、.jsonl.zst 圧縮）を読む。"""

    def session(self, name, source, rows, cwd='D:/proj'):
        lines = [{'timestamp': '2026-01-01T00:00:00Z', 'type': 'session_meta',
                  'payload': {'id': name, 'cwd': cwd, 'source': source}}] + rows
        p = self.folder/'sessions'/'2026'/(name + '.jsonl')
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in lines) + '{壊れた行\n', encoding='utf-8')
        return p

    def user(self, when, *content):
        return {'timestamp': when, 'type': 'event_msg',
                'payload': {'type': 'item_completed', 'item': {'type': 'UserMessage', 'content': list(content)}}}

    def text(self, t):
        return {'type': 'text', 'text': t, 'text_elements': []}

    def read(self):
        import datetime as dt
        since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30)
        with contextlib.redirect_stdout(io.StringIO()):
            return history.read_codex(str(self.folder/'sessions'), since)

    def now(self):
        import datetime as dt
        return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.123Z')

    def test_reads_new_format_and_skips_copies_and_automation(self):
        now = self.now()
        self.session('human', 'vscode', [
            self.user(now, {'type': 'local_image', 'path': 'a.png'}, self.text('図がずれている')),
            # response_item の role=user は前置きつきの写し。数えると二重になる
            {'timestamp': now, 'type': 'response_item',
             'payload': {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': '図がずれている'}]}},
            {'timestamp': now, 'type': 'compacted',
             'payload': {'message': '', 'replacement_history': [{'role': 'user', 'content': '再掲'}]}},
            self.user(now, self.text('# Context from my IDE setup:\n\n## Active file: a.py\n\n## Open tabs:\n- a.py\n\n## My request:\nテストを足して')),
            self.user(now, self.text('# Files mentioned by the user:\n\n## 画像1.jpg: C:\\Users\\me\\画像1.jpg\n\n## My request for Codex:\n線が重なっている')),
            self.user(now, self.text('<task-notification>取り込まれた Claude の制御出力</task-notification>')),
            self.user(now, self.text('This session is being continued from a previous conversation')),
            self.user('2000-01-01T00:00:00Z', self.text('古い発話')),
            {'timestamp': now, 'type': 'event_msg', 'payload': {'type': 'user_message', 'message': '旧形式の発話'}},
        ])
        self.session('exec', 'exec', [self.user(now, self.text('second-opinion の相談'))])
        self.session('guardian', {'subagent': {'other': 'guardian'}}, [self.user(now, self.text('The following is the Codex agent'))])
        got = sorted((p['session'], p['text'], p['image']) for p in self.read())
        self.assertEqual(got, [('human', 'テストを足して', False), ('human', '図がずれている', True),
                               ('human', '旧形式の発話', False), ('human', '線が重なっている', True)])

    def test_reads_zst_with_available_decompressor(self):
        p = self.session('zipped', 'cli', [self.user(self.now(), self.text('圧縮された発話'))])
        z = p.with_name(p.name + '.zst')
        z.write_bytes(b'ZST' + p.read_bytes())
        p.unlink()
        original = history.zstd_reader
        history.zstd_reader = lambda: (lambda path: Path(path).read_bytes()[3:])
        try:
            got = self.read()
        finally:
            history.zstd_reader = original
        self.assertEqual([(x['session'], x['text']) for x in got], [('zipped', '圧縮された発話')])

    def test_zst_without_decompressor_is_usage_error_not_silent_zero(self):
        p = self.session('zipped', 'cli', [self.user(self.now(), self.text('圧縮された発話'))])
        p.rename(p.with_name(p.name + '.zst'))
        original = history.zstd_reader
        history.zstd_reader = lambda: None
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                code = history.main(['--codex-sessions', str(self.folder/'sessions'), '-o', str(self.folder/'s.json')])
        finally:
            history.zstd_reader = original
        self.assertEqual(code, 2)
        self.assertIn('zstandard', out.getvalue())

    def test_broken_zst_is_reported_and_skipped(self):
        self.session('plain', 'cli', [self.user(self.now(), self.text('読める発話'))])
        (self.folder/'sessions'/'2026'/'broken.jsonl.zst').write_bytes(b'not zstd')
        original = history.zstd_reader
        def boom(path):
            raise ValueError('bad frame')
        history.zstd_reader = lambda: boom
        out = io.StringIO()
        try:
            import datetime as dt
            with contextlib.redirect_stdout(out):
                got = history.read_codex(str(self.folder/'sessions'), dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30))
        finally:
            history.zstd_reader = original
        self.assertEqual([x['text'] for x in got], ['読める発話'])
        self.assertIn('broken.jsonl.zst', out.getvalue())


class ExcelTests(TemporaryCase):
    WORKBOOK = ('<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="表" sheetId="1" r:id="rId1"/></sheets></workbook>')
    RELS = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="worksheet" Target="worksheets/sheet1.xml"/></Relationships>')

    def book(self, cells):
        p = self.folder/'calc.xlsx'
        with zipfile.ZipFile(p, 'w') as z:
            z.writestr('xl/workbook.xml', self.WORKBOOK)
            z.writestr('xl/_rels/workbook.xml.rels', self.RELS)
            z.writestr('xl/worksheets/sheet1.xml',
                       '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                       '<sheetData><row r="1">%s</row></sheetData></worksheet>' % cells)
        return p

    def run_script(self, script, *args):
        return subprocess.run([sys.executable, str(EXCEL/'scripts'/script), *map(str, args)],
                              capture_output=True, text=True, encoding='utf-8',
                              env=dict(os.environ, PYTHONIOENCODING='utf-8'))

    def test_recalc_scan_counts_blank_result_and_array_and_shared(self):
        p = self.book('<c r="A1" t="str"><f>IF(B1&gt;0,B1,"")</f><v></v></c>'
                      '<c r="B1"><f t="array" ref="B1">SUM(C1:C2*2)</f><v>4</v></c>'
                      '<c r="C1" t="e"><f t="shared" ref="C1:D1" si="0">1/0</f><v>#DIV/0!</v></c>'
                      '<c r="D1" t="e"><f t="shared" si="0"/><v>#DIV/0!</v></c>'
                      '<c r="E1"><f>F1*2</f></c>'
                      '<c r="F1" t="inlineStr"><is><t>#N/A</t></is></c>')
        formulas, uncalculated, errors, summary = recalc.scan(p)
        self.assertEqual(formulas, 5)
        self.assertEqual(uncalculated, 1)  # E1 だけ。空文字を返す A1 は計算済み
        self.assertEqual(summary, {'#DIV/0!': 2})  # 文字列の "#N/A" はエラーではない
        self.assertEqual([e['formula'] for e in errors], ['=1/0', '（C1 の共有数式）'])

    def test_strip_cached_values_keeps_constants(self):
        src = self.book('<c r="A1"><v>5</v></c><c r="B1"><f>A1*2</f><v>999</v></c>'
                        '<c r="C1"><f t="shared" si="0"/><v>1</v></c>')
        dst = self.folder/'stripped.xlsx'
        recalc.strip_cached_values(src, dst)
        with zipfile.ZipFile(dst) as z:
            xml = z.read('xl/worksheets/sheet1.xml').decode()
        self.assertIn('<c r="A1"><v>5</v></c>', xml)
        self.assertIn('<c r="B1"><f>A1*2</f></c>', xml)
        self.assertIn('<c r="C1"><f t="shared" si="0"/></c>', xml)

    @unittest.skipUnless(recalc.find_soffice(), 'LibreOffice が無い')
    def test_recalc_ignores_stale_cached_value(self):
        src = EXCEL/'evals/files/stale_cache.xlsx'
        before = src.read_bytes()
        result = self.run_script('recalc_check.py', src)
        self.assertEqual(result.returncode, 1, result.stderr)
        out = json.loads(result.stdout)
        self.assertEqual([(e['cell'], e['error']) for e in out['errors']], [('D4', '#DIV/0!')])
        self.assertEqual(src.read_bytes(), before)

    @unittest.skipUnless(HAS_OPENPYXL, 'openpyxl が無い')
    def test_inspect_unknown_sheet_is_usage_error(self):
        result = self.run_script('inspect_xlsx.py', EXCEL/'evals/files/stale_cache.xlsx', '--sheet', '無い')
        self.assertEqual(result.returncode, 2)
        self.assertNotIn('Traceback', result.stderr)

    @unittest.skipUnless(HAS_OPENPYXL, 'openpyxl が無い')
    def test_inspect_and_diff_on_bloated_sheet(self):
        import openpyxl
        src = EXCEL/'evals/files/bloated_blank_if.xlsx'
        result = self.run_script('inspect_xlsx.py', src)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('A1:C4（4 行 × 3 列）', result.stdout)
        self.assertIn('使用範囲は A1:GR100000', result.stdout)
        after = self.folder/'after.xlsx'
        wb = openpyxl.load_workbook(src)
        wb.active['B3'] = 65
        wb.save(after)
        result = self.run_script('diff_xlsx.py', src, after)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('変わったセル: 1 件（範囲 B3:B3）', result.stdout)
        self.assertIn('| B3 | 値 | （空） | 65 |', result.stdout)


@unittest.skipUnless(HAS_PPTX, 'python-pptx が無い')
class PowerPointTests(TemporaryCase):
    DECK = PPT/'evals/files/q3_report.pptx'

    def run_script(self, *args):
        return subprocess.run([sys.executable, str(PPT/'scripts/inspect_pptx.py'), *map(str, args)],
                              capture_output=True, text=True, encoding='utf-8',
                              env=dict(os.environ, PYTHONIOENCODING='utf-8'))

    def helpers(self):
        import re
        md = (PPT/'references/python-pptx-helpers.md').read_text(encoding='utf-8')
        blocks = re.findall(r"```python\n(.*?)```", md, re.S)
        g = {}
        exec(blocks[0], g)
        return g

    def test_check_finds_empty_placeholder_table_overlap_and_hidden_slide(self):
        result = self.run_script(self.DECK, '--check')
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('スライド 1（画像 p1）: 「Subtitle 2」が空のプレースホルダ', result.stdout)
        self.assertIn('スライド 4（画像 p3）: 「Table 2」と「TextBox 3」が重なっている', result.stdout)
        self.assertIn('スライド 5（画像 p4）: 「Content Placeholder 2」の文字があふれている疑い', result.stdout)
        self.assertIn('非表示スライド: 3', result.stdout)
        self.assertNotIn('スライド 2', result.stdout)  # 収まっているスライドは何も出さない
        self.assertNotIn('ph[', result.stdout)  # --check だけなら図形一覧は出さない

    def test_full_shows_table_cells(self):
        result = self.run_script(self.DECK, '--slides', '4', '--full')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('3 | ログが重複する | 11/19', result.stdout)

    def test_bad_slide_range_is_usage_error(self):
        for spec in ('a', '9', '3-1', ',', '1-', '1,,2'):
            result = self.run_script(self.DECK, '--slides', spec)
            self.assertEqual(result.returncode, 2, spec)
            self.assertNotIn('Traceback', result.stderr)

    def test_delete_then_add_keeps_every_slide(self):
        g = self.helpers()
        prs = g['Presentation'](str(self.DECK))
        g['delete_slide'](prs, 2)
        prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = '次回の報告は12月'
        out = self.folder/'out.pptx'
        prs.save(str(out))
        with zipfile.ZipFile(out) as z:
            names = z.namelist()
        self.assertEqual(len(names), len(set(names)))
        titles = [s.shapes.title.text for s in g['Presentation'](str(out)).slides]
        self.assertEqual(titles, ['第3四半期の不具合報告', '不具合は 3 件に減った', '残課題の一覧',
                                  '再発防止の取り組み', '次回の報告は12月'])

    def check(self, prs):
        out = self.folder/'case.pptx'
        prs.save(str(out))
        result = self.run_script(out, '--check')
        self.assertNotIn('Traceback', result.stderr)
        return result

    def test_check_edge_cases(self):
        from pptx import Presentation
        from pptx.chart.data import CategoryChartData
        from pptx.enum.chart import XL_CHART_TYPE
        from pptx.util import Mm, Pt
        prs = Presentation()
        blank = prs.slide_layouts[6]
        # 1: 段落に指定した 10pt（run には指定なし）と、空段落だけが 10pt の枠
        s = prs.slides.add_slide(blank)
        tb = s.shapes.add_textbox(Mm(10), Mm(10), Mm(100), Mm(20))
        tb.text_frame.text = '段落で小さくした'
        tb.text_frame.paragraphs[0].font.size = Pt(10)
        tb2 = s.shapes.add_textbox(Mm(10), Mm(60), Mm(100), Mm(30))
        tb2.text_frame.text = '本文'
        tb2.text_frame.add_paragraph().font.size = Pt(10)
        # 2: 表のセルの 8pt
        s = prs.slides.add_slide(blank)
        cell = s.shapes.add_table(1, 1, Mm(10), Mm(10), Mm(60), Mm(20)).table.cell(0, 0)
        cell.text = '細かい表'
        cell.text_frame.paragraphs[0].runs[0].font.size = Pt(8)
        # 3: 折り返さない枠に4段落（縦にあふれる）
        s = prs.slides.add_slide(blank)
        tb = s.shapes.add_textbox(Mm(10), Mm(10), Mm(100), Mm(10))
        tb.text_frame.text = '一'
        for _ in range(3):
            tb.text_frame.add_paragraph().text = '二'
        # 4: グラフと画像の重なり
        s = prs.slides.add_slide(blank)
        data = CategoryChartData()
        data.categories = ['a', 'b']
        data.add_series('x', (1, 2))
        s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Mm(10), Mm(10), Mm(80), Mm(60), data).name = 'グラフ'
        png = self.folder/'dot.png'
        import base64
        png.write_bytes(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg=='))
        s.shapes.add_picture(str(png), Mm(50), Mm(30), Mm(60), Mm(40)).name = '写真'
        # 5: 同じグループの中の重なりは見ない／90度回転したグループの子はスライド外へ出る
        s = prs.slides.add_slide(blank)
        g = s.shapes.add_group_shape()
        card = g.shapes.add_textbox(Mm(150), Mm(20), Mm(80), Mm(40))
        card.text_frame.text = 'カードの見出し'
        inner = g.shapes.add_textbox(Mm(160), Mm(30), Mm(60), Mm(20))
        inner.text_frame.text = 'カードの本文'
        g2 = s.shapes.add_group_shape()
        long = g2.shapes.add_textbox(Mm(10), Mm(170), Mm(200), Mm(10))
        long.text_frame.text = '横長の帯'
        long.name = '帯'
        g2._element.grpSpPr.find('{http://schemas.openxmlformats.org/drawingml/2006/main}xfrm').set('rot', str(90 * 60000))
        out = self.check(prs).stdout
        self.assertIn('スライド 1: 「TextBox 1」に 10pt の文字がある', out)
        self.assertNotIn('「TextBox 2」に', out)  # 空段落の 10pt は数えない
        self.assertIn('スライド 2: 「Table 1」に 8pt の文字がある', out)
        self.assertIn('スライド 3: 「TextBox 1」の文字があふれている疑い（推定: 必要な高さ', out)
        self.assertIn('「グラフ」と「写真」が重なっている', out)
        self.assertNotIn('カード', out)
        self.assertIn('スライド 5: 「帯」がスライドの外にはみ出している', out)

    def test_delete_linked_slide_removes_link(self):
        g = self.helpers()
        prs = g['Presentation']()
        slides = [prs.slides.add_slide(prs.slide_layouts[5]) for _ in range(3)]
        for i, s in enumerate(slides):
            s.shapes.title.text = 's%d' % i
        slides[0].shapes.title.click_action.target_slide = slides[1]
        g['delete_slide'](prs, 1)
        out = self.folder/'link.pptx'
        prs.save(str(out))
        with zipfile.ZipFile(out) as z:
            names = z.namelist()
            first = z.read('ppt/slides/slide1.xml').decode()
        self.assertEqual(len(names), len(set(names)))
        self.assertNotIn('hlinkClick', first)
        self.assertEqual([s.shapes.title.text for s in g['Presentation'](str(out)).slides], ['s0', 's2'])

    def test_potx_opens(self):
        potx = self.folder/'t.potx'
        with zipfile.ZipFile(self.DECK) as src, zipfile.ZipFile(potx, 'w') as dst:
            for item in src.infolist():
                data = src.read(item.filename)
                if item.filename == '[Content_Types].xml':
                    data = data.replace(b'presentationml.presentation.main+xml', b'presentationml.template.main+xml')
                dst.writestr(item, data)
        self.assertEqual(len(self.helpers()['open_template'](str(potx)).slides), 5)
        result = self.run_script(potx, '--outline')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('スライド 4（Title Only・画像 p3）: 残課題の一覧', result.stdout)


@unittest.skipUnless(HAS_DOCX, 'python-docx が無い')
class WordTests(TemporaryCase):
    MANUAL = WORD/'evals/files/manual.docx'

    def run_script(self, name, *args):
        return subprocess.run([sys.executable, str(WORD/'scripts'/name), *map(str, args)],
                              capture_output=True, text=True, encoding='utf-8',
                              env=dict(os.environ, PYTHONIOENCODING='utf-8'))

    def replace(self, src, *args):
        out = self.folder/'out.docx'
        if out.exists():
            out.unlink()
        return self.run_script('docx_replace.py', src, out, *args), out

    def test_inspect_reads_hidden_text(self):
        result = self.run_script('inspect_docx.py', self.MANUAL)
        self.assertEqual(result.returncode, 0, result.stderr)
        for text in ('対象機種: Alpha 2',                     # コンテンツコントロールの中
                     '[テキストボックス] Alpha 2 クイックガイド',
                     '（Alpha 2 の後継機を除く）',            # 変更履歴で挿入した文字
                     '[^2]: Alpha 2 は2024年4月に発売した。',
                     '先頭ページのヘッダー: Alpha 2 取扱説明書',
                     '| 項目 | ← | 値 |',                    # 横に結合したセルを繰り返さない
                     'テキストボックス 1、脚注 1'):
            self.assertIn(text, result.stdout)
        outline = self.run_script('inspect_docx.py', self.MANUAL, '--outline').stdout
        self.assertIn('§3 ## 対応機種', outline)
        part = self.run_script('inspect_docx.py', self.MANUAL, '--section', '2').stdout
        self.assertIn('AC 100 V', part)
        self.assertNotIn('クイックガイド', part)
        bad = self.run_script('inspect_docx.py', self.MANUAL, '--section', '9')
        self.assertEqual(bad.returncode, 2)

    def test_long_body_prints_outline_only(self):
        import docx
        d = docx.Document()
        for i in range(30):
            d.add_heading('節%d' % i, level=1)
            d.add_paragraph('本文' * 400)
        src = self.folder/'long.docx'
        d.save(str(src))
        out = self.run_script('inspect_docx.py', src).stdout
        self.assertIn('§30 # 節29', out)
        self.assertNotIn('本文本文', out)
        self.assertIn('本文本文', self.run_script('inspect_docx.py', src, '--full').stdout)

    def test_dry_run_matches_real_run_and_covers_every_story(self):
        import re
        dry, out = self.replace(self.MANUAL, '--find', 'Alpha 2', '--replace', 'Beta 3', '--dry-run')
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertFalse(out.exists())
        real, out = self.replace(self.MANUAL, '--find', 'Alpha 2', '--replace', 'Beta 3')
        self.assertEqual(real.returncode, 0, real.stderr)
        line = '置換 7 件（本文 3、本文のテキストボックス 1、本文・他の変更履歴の挿入の中 1、脚注 1、ヘッダー 1）'
        self.assertIn(line, dry.stdout)
        self.assertIn(line, real.stdout)
        text = self.run_script('inspect_docx.py', out).stdout
        self.assertNotIn('Alpha 2', text)
        self.assertIn('型番\tBeta 3', text)
        # テキストボックスは Choice と Fallback の2通り保存されている。両方とも置換する
        with zipfile.ZipFile(out) as z:
            xml = z.read('word/document.xml').decode('utf-8')
        boxes = re.findall(r'<w:txbxContent>(.*?)</w:txbxContent>', xml)
        self.assertEqual(len(boxes), 2)
        self.assertTrue(all('Beta 3' in b and 'Alpha 2' not in b for b in boxes))

    def test_chained_finds_are_counted_like_the_real_run(self):
        dry, _ = self.replace(self.MANUAL, '--find', 'Alpha 2', '--replace', 'X', '--find', 'X', '--replace', 'Y',
                              '--dry-run')
        self.assertIn('連鎖', dry.stdout)
        self.assertIn('X → Y: 置換 7 件', dry.stdout)

    def test_match_across_tab_break_or_note_is_not_replaced(self):
        import docx
        d = docx.Document()
        p = d.add_paragraph('項目A')
        p.runs[0].add_tab()
        p.add_run('旧製品')
        p2 = d.add_paragraph('改行前')
        p2.runs[0].add_break()
        p2.add_run('改行後')
        src = self.folder/'tab.docx'
        d.save(str(src))
        for find in ('A旧', '前改'):
            result, out = self.replace(src, '--find', find, '--replace', 'X')
            self.assertEqual(result.returncode, 1, find)
            self.assertFalse(out.exists())
        result, out = self.replace(self.MANUAL, '--find', 'である。', '--replace', 'だ。')
        self.assertEqual(result.returncode, 1)
        self.assertIn('置換しなかった 1 件', result.stdout)
        self.assertFalse(out.exists())

    def test_track_splits_runs_and_keeps_format(self):
        import docx
        d = docx.Document()
        p = d.add_paragraph()
        p.add_run('AB').bold = True
        p.add_run('CD')
        src = self.folder/'runs.docx'
        d.save(str(src))
        result, out = self.replace(src, '--find', 'BC', '--replace', 'X', '--track', '佐藤')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('変更履歴: 挿入 1・削除 1', result.stdout)
        body = docx.Document(str(out)).element.body
        W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
        dels = [''.join(t.text for t in el.iter(W+'delText')) for el in body.iter(W+'del')]
        self.assertEqual(dels, ['BC'])
        ins = next(body.iter(W+'ins'))
        self.assertIsNotNone(ins.find('.//' + W + 'b'))            # 一致範囲の先頭（太字）の書式
        # Word は w:date を現地時刻として扱う（Word 2021 で確認）。現地時刻に Z を付けて書く
        import datetime
        self.assertEqual(ins.get(W+'date')[:13], datetime.datetime.now().strftime('%Y-%m-%dT%H'))
        text = self.run_script('inspect_docx.py', out).stdout
        self.assertIn('AXD', text)

    def test_track_stops_inside_other_insertion(self):
        result, out = self.replace(self.MANUAL, '--find', 'Alpha 2', '--replace', 'Beta 3', '--track', '佐藤')
        self.assertEqual(result.returncode, 1)
        self.assertIn('他の変更履歴の挿入の中', result.stdout)
        self.assertFalse(out.exists())
        result, out = self.replace(self.MANUAL, '--find', 'Alpha 2', '--replace', 'Beta 3', '--track', '佐藤',
                                   '--allow-missing')
        self.assertIn('変更履歴: 挿入 6・削除 6', result.stdout)
        import docx
        ids = [el.get('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}id')
               for el in docx.Document(str(out)).element.body.iter()
               if isinstance(el.tag, str) and el.tag.rsplit('}', 1)[-1] in ('ins', 'del')]
        self.assertEqual(len(ids), len(set(ids)))
        summary = self.run_script('inspect_docx.py', out).stdout
        self.assertIn('変更履歴の挿入 7、変更履歴の削除 6', summary)

    def xml_doc(self, name, body_xml, setup=None):
        """本文の XML を差し込んだ文書を作る。"""
        import docx
        from docx.oxml import parse_xml
        from docx.oxml.ns import nsdecls
        d = docx.Document()
        body = d.element.body
        sect = body[-1]
        for el in parse_xml('<w:body %s %s>%s</w:body>' % (nsdecls('w'), nsdecls('r'), body_xml)):
            sect.addprevious(el)
        if setup:
            setup(d)
        path = self.folder/name
        d.save(str(path))
        return path

    def test_boundaries_from_review(self):
        # フィールドの境目・リンクの境目をまたぐ一致は置換しない
        src = self.xml_doc('field.docx',
                           '<w:p><w:r><w:t>A</w:t></w:r><w:fldSimple w:instr="PAGE"><w:r><w:t>1</w:t></w:r>'
                           '</w:fldSimple></w:p>'
                           '<w:p><w:r><w:t>A</w:t></w:r><w:hyperlink r:id="rIdX"><w:r><w:t>B</w:t></w:r>'
                           '</w:hyperlink></w:p>')
        for find in ('A1', 'AB'):
            result, out = self.replace(src, '--find', find, '--replace', 'X', '--track', 'R')
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn('置換しなかった 1 件', result.stdout)
            self.assertFalse(out.exists())
        # フィールドの結果の中だけの一致は置換し、場所に出す
        result, _ = self.replace(src, '--find', '1', '--replace', '2', '--dry-run')
        self.assertIn('本文・フィールドの結果 1', result.stdout)
        # 空の w:t を挟んでも --track が落ちない
        src = self.xml_doc('empty.docx', '<w:p><w:r><w:t>A</w:t></w:r><w:r><w:t/></w:r><w:r><w:t>B</w:t></w:r></w:p>')
        result, _ = self.replace(src, '--find', 'AB', '--replace', 'X', '--track', 'R')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('変更履歴: 挿入 1・削除 1', result.stdout)
        # 削除済みのテキストボックスの中は対象外
        box = ('<w:p><w:del w:id="5" w:author="a" w:date="2026-01-01T00:00:00Z"><w:r><w:pict><v:rect '
               'xmlns:v="urn:schemas-microsoft-com:vml"><v:textbox><w:txbxContent><w:p><w:r><w:t>AB</w:t></w:r>'
               '</w:p></w:txbxContent></v:textbox></v:rect></w:pict></w:r></w:del></w:p>')
        result, _ = self.replace(self.xml_doc('delbox.docx', box), '--find', 'AB', '--replace', 'X')
        self.assertEqual(result.returncode, 1)
        self.assertIn('置換 0 件', result.stdout)

    def test_inspect_tables_headings_and_long_plain_text(self):
        cell = '<w:tc><w:p><w:r><w:t>%s</w:t></w:r></w:p></w:tc>'
        nested = ('<w:tbl><w:tr><w:tc><w:p><w:r><w:t>OUTER</w:t></w:r></w:p><w:tbl><w:tr>' + cell % 'INNER' +
                  '</w:tr></w:tbl><w:p/></w:tc></w:tr></w:tbl>'
                  '<w:tbl><w:tblGrid><w:gridCol/><w:gridCol/></w:tblGrid><w:tr>' + cell % 'H1' + cell % 'H2' +
                  '</w:tr><w:tr><w:trPr><w:gridBefore w:val="1"/></w:trPr>' + cell % 'VALUE' + '</w:tr></w:tbl>'
                  '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr></w:p>'
                  '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>本当の見出し</w:t></w:r></w:p>')
        src = self.xml_doc('tables.docx', nested)
        out = self.run_script('inspect_docx.py', src).stdout
        self.assertIn('| OUTER [表: INNER] |', out)
        self.assertIn('|  | VALUE |', out)
        self.assertIn('§1 # 本当の見出し', self.run_script('inspect_docx.py', src, '--outline').stdout)
        # 見出しの無い長い文書は先頭だけを出す
        import docx
        d = docx.Document()
        for _ in range(30):
            d.add_paragraph('本文' * 400)
        long = self.folder/'plain.docx'
        d.save(str(long))
        out = self.run_script('inspect_docx.py', long).stdout
        self.assertIn('見出しが無いので先頭', out)
        self.assertLess(len(out), 25000)

    def test_review_markup_helpers_use_local_time_and_fresh_ids(self):
        import re
        import docx
        md = (WORD/'references/review-markup.md').read_text(encoding='utf-8')
        g = {}
        exec(re.findall(r"```python\n(.*?)```", md, re.S)[1], g)
        import datetime
        self.assertTrue(g['NOW'].startswith(datetime.datetime.now().strftime('%Y-%m-%dT%H')))
        d = docx.Document(str(self.MANUAL))
        p = d.add_paragraph('消す文')
        g['tracked_insert'](d, p, '足す文', 'R')
        g['tracked_delete'](d, p.runs[0], 'R')
        out = self.folder/'rev.docx'
        d.save(str(out))
        summary = self.run_script('inspect_docx.py', out).stdout
        self.assertIn('変更履歴の挿入 2、変更履歴の削除 1', summary)
        ids = [el.get(g['qn']('w:id')) for el in d.element.body.iter() if isinstance(el.tag, str)
               and el.tag in (g['qn']('w:ins'), g['qn']('w:del'))]
        self.assertEqual(len(ids), len(set(ids)))   # 既存の 901 と重ならない


@unittest.skipUnless(HAS_PYPDF, 'pypdf が無い')
class PdfTests(TemporaryCase):
    FILES = PDF/'evals/files'
    SHORT_PDF = (b'%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n'
                 b'2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n'
                 b'3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R'
                 b'/Resources<</Font<</F1 5 0 R>>>>>>endobj\n'
                 b'4 0 obj<</Length 44>>stream\nBT /F1 12 Tf 72 720 Td (Short page) Tj ET\nendstream endobj\n'
                 b'5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\n'
                 b'trailer<</Root 1 0 R>>\nstartxref\n0\n%%EOF\n')

    def run_script(self, script, *args):
        result = subprocess.run([sys.executable, str(PDF/'scripts'/script), *map(str, args)],
                                capture_output=True, text=True, encoding='utf-8',
                                env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        self.assertNotIn('Traceback', result.stderr)
        return result

    def meta(self, pdf):
        result = self.run_script('pdf_extract.py', 'meta', pdf)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def pngs(self, pdf, dpi, count):
        result = self.run_script('pdf_to_png.py', pdf, '--outdir', self.folder, '--dpi', dpi)
        self.assertEqual(result.returncode, 0, result.stderr)
        paths = result.stdout.splitlines()
        self.assertEqual(len(paths), count)
        return paths

    def test_text_reports_image_only_page_in_mixed_document(self):
        # 4ページ中1ページだけ画像。全体の平均では文字数が足りてしまい、以前は終了コード0だった
        result = self.run_script('pdf_extract.py', 'text', self.FILES/'minutes.pdf')
        self.assertEqual(result.returncode, 1)
        self.assertIn('文字がほとんど取れないページ: 3（', result.stderr)
        self.assertIn('リリースは11月20日', result.stdout)

    def test_text_does_not_flag_short_page_without_image(self):
        # 本文の短いページ（Windows の Word で18字の文書）を、スキャンの疑いとして挙げていた
        garbage = self.file('broken.pdf', 'not a pdf')
        broken = self.run_script('pdf_extract.py', 'text', garbage)  # 壊れた PDF はトレースバックしていた
        self.assertEqual(broken.returncode, 1)
        self.assertIn('PDF を開けない', broken.stderr)
        self.assertEqual(self.run_script('pdf_ops.py', 'list-fields', garbage).returncode, 1)
        short = self.folder/'short.pdf'
        short.write_bytes(self.SHORT_PDF)
        result = self.run_script('pdf_extract.py', 'text', short)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Short page', result.stdout)

    def test_bad_page_spec_is_usage_error(self):
        # 範囲外・逆順は以前、何もせず終了コード0（rotate は未変更の複製を書き出していた）
        src = self.FILES/'minutes.pdf'
        for spec in ('9', '3-1', 'a', ',', '1-', '0', '', '1 2'):
            for args in (('pdf_extract.py', 'text', src, '--pages', spec),
                         ('pdf_ops.py', 'rotate', src, self.folder/'r.pdf', '--degrees', '90', '--pages', spec),
                         ('pdf_ops.py', 'split', src, '--outdir', self.folder, '--ranges', spec),
                         ('pdf_ops.py', 'stamp', src, self.folder/'r.pdf',
                          '--stamp', self.FILES/'stamp_confidential.pdf', '--pages', spec),
                         ('pdf_to_png.py', src, '--outdir', self.folder, '--pages', spec)):
                self.assertEqual(self.run_script(*args).returncode, 2, (args[0], args[1], spec))
        self.assertEqual(list(self.folder.iterdir()), [])
        self.assertEqual(self.run_script('pdf_extract.py', 'text', src, '--pages', '1, 2').returncode, 0)

    def test_large_text_needs_out(self):
        big = self.folder/'big.pdf'
        from pypdf import PdfWriter
        w = PdfWriter()
        for _ in range(40):
            w.append(str(self.FILES/'minutes.pdf'))
        w.write(str(big))
        result = self.run_script('pdf_extract.py', 'text', big)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, '')
        out = self.folder/'big.txt'
        result = self.run_script('pdf_extract.py', 'text', big, '--out', out)
        self.assertEqual(result.stdout.strip(), str(out))
        self.assertIn('=== page 160 ===', out.read_text(encoding='utf-8'))

    def test_meta_shows_size_and_rotation_per_page(self):
        self.assertEqual(self.meta(self.FILES/'mixed_orientation.pdf')['page_layout'],
                         ['1: 210x297mm', '2: 297x210mm', '3: 210x297mm 回転90'])

    def test_encrypted_tables_is_not_traceback(self):
        enc = self.folder/'enc.pdf'
        r = self.run_script('pdf_ops.py', 'encrypt', self.FILES/'minutes.pdf', enc, '--password', 'pw')
        if r.returncode == 2:
            self.skipTest('cryptography が無い')
        self.assertEqual(self.run_script('pdf_extract.py', 'tables', enc).returncode, 1)

    def edited_form(self, edit):
        from pypdf import PdfWriter
        w = PdfWriter(clone_from=str(self.FILES/'application_form.pdf'))
        edit(w, {str(f.get_object()['/T']): f for f in w._root_object['/AcroForm']['/Fields']})
        out = self.folder/'form.pdf'
        w.write(str(out))
        return out

    def fill(self, values, form=None):
        data = self.file('v.json', json.dumps(values, ensure_ascii=False))
        out = self.folder/'filled.pdf'
        return self.run_script('pdf_ops.py', 'fill-form', form or self.FILES/'application_form.pdf',
                               out, '--data', data), out

    def test_fill_form_rejects_bad_values(self):
        # 以前は選択肢に無い "Z" も、テキスト欄への数値も、そのまま入れて終了コード0だった
        for values, message in (({'dept': 'Z'}, "dept: 'Z' は選択肢に無い"),
                                ({'employee_no': 1234}, 'employee_no: 値は文字列で書く')):
            result, out = self.fill(values)
            self.assertEqual(result.returncode, 1)
            self.assertIn(message, result.stderr)
            self.assertFalse(out.exists())
        self.assertEqual(self.fill({})[0].returncode, 2)

    def test_fill_form_checks_box_without_leading_slash(self):
        # 以前は "Yes" を入れると /V だけ変わり、チェックは付かないまま終了コード0だった
        result, out = self.fill({'agree': 'Yes', 'style': 'onsite', 'name': '山田花子'})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('記入したページ: 1', result.stderr)
        self.assertIn('フィールドのフォントで表せない文字', result.stderr)
        from pypdf import PdfReader
        states = {}
        for a in PdfReader(str(out)).pages[0]['/Annots']:
            a = a.get_object()
            name = a.get('/T') or a['/Parent'].get_object()['/T']
            if a.get('/AS') not in (None, '/Off'):
                states[str(name)] = str(a['/AS'])
        self.assertEqual(states, {'agree': '/Yes', 'style': '/onsite'})

    def test_fill_form_refuses_same_leaf_name(self):
        # pypdf は末端の /T でも一致させるので、"name" を渡すと "group.name" にも書かれていた
        from pypdf.generic import ArrayObject, DictionaryObject, NameObject, TextStringObject

        def edit(w, fields):
            kid = fields['employee_no']
            kid.get_object()[NameObject('/T')] = TextStringObject('name')
            group = w._add_object(DictionaryObject({NameObject('/T'): TextStringObject('group'),
                                                    NameObject('/Kids'): ArrayObject([kid])}))
            kid.get_object()[NameObject('/Parent')] = group
            top = w._root_object['/AcroForm']['/Fields']
            top[list(top).index(kid)] = group
        form = self.edited_form(edit)
        result, out = self.fill({'name': '山田'}, form)
        self.assertEqual(result.returncode, 1)
        self.assertIn('group.name', result.stderr)
        result, out = self.fill({'group.name': 'A1234'}, form)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_fill_form_uses_export_value_of_option_pair(self):
        # /Opt が [保存値, 表示名] の組だと、以前は配列の文字列表現を選択肢として出していた
        from pypdf.generic import ArrayObject, NameObject, TextStringObject

        def edit(w, fields):
            fields['dept'].get_object()[NameObject('/Opt')] = ArrayObject(
                [ArrayObject([TextStringObject(v), TextStringObject(l)])
                 for v, l in (('dev', '開発'), ('qa', '品質保証'), ('sales', '営業'))])
        form = self.edited_form(edit)
        listing = self.run_script('pdf_ops.py', 'list-fields', form)
        dept = [f for f in json.loads(listing.stdout) if f['name'] == 'dept'][0]
        self.assertEqual((dept['options'], dept['labels']), (['dev', 'qa', 'sales'], ['開発', '品質保証', '営業']))
        result, _ = self.fill({'dept': '品質保証'}, form)
        self.assertEqual(result.returncode, 1)
        self.assertIn('options の値を使う（qa）', result.stderr)
        self.assertEqual(self.fill({'dept': 'qa'}, form)[0].returncode, 0)

    @unittest.skipUnless(HAS_PDFIUM, 'pypdfium2 か Pillow が無い')
    def test_png_draws_form_values(self):
        # 以前は init_forms を呼ばず、記入した値もフィールドの枠も画像に出なかった
        from PIL import Image, ImageChops
        result, out = self.fill({'agree': '/Yes'})
        self.assertEqual(result.returncode, 0, result.stderr)
        inside = (183, 842 - 682, 197, 842 - 668)  # チェックボックスの枠の内側
        filled = Image.open(self.pngs(out, '72', 1)[0]).convert('L').crop(inside)
        blank = Image.open(self.pngs(self.FILES/'application_form.pdf', '72', 1)[0]).convert('L').crop(inside)
        self.assertLess(filled.getextrema()[0], 100)  # 印が描かれている
        self.assertIsNotNone(ImageChops.difference(filled, blank).getbbox())

    def red_box(self, path):
        from PIL import Image
        im = Image.open(path).convert('RGB')
        red = [(x, y) for y in range(im.height) for x in range(im.width)
               if (lambda p: p[0] > 200 and p[1] < 230 and p[0] - p[1] > 30)(im.getpixel((x, y)))]
        xs, ys = [x for x, _ in red], [y for _, y in red]
        return im, (min(xs), min(ys), max(xs) + 1, max(ys) + 1)

    @unittest.skipUnless(HAS_PDFIUM, 'pypdfium2 か Pillow が無い')
    def test_stamp_is_centered_and_upright_on_every_page(self):
        # 以前は横向きのページで上に寄り、回転90のページで横倒しになった
        from PIL import ImageChops, ImageStat
        out = self.folder/'stamped.pdf'
        r = self.run_script('pdf_ops.py', 'stamp', self.FILES/'mixed_orientation.pdf', out,
                            '--stamp', self.FILES/'stamp_confidential.pdf')
        self.assertEqual(r.returncode, 0, r.stderr)
        crops = []
        for path in self.pngs(out, '30', 3):
            im, (x0, y0, x1, y1) = self.red_box(path)
            self.assertAlmostEqual((x0 + x1) / 2 / im.width, 0.5, delta=0.05, msg=path)
            self.assertAlmostEqual((y0 + y1) / 2 / im.height, 0.5, delta=0.08, msg=path)
            crops.append(im.crop((x0, y0, x1, y1)).convert('L'))
        # 縦のページの印を基準に、横・回転90のページの印が同じ向き（逆さでもない）か比べる
        ref = crops[0]
        for crop in crops[1:]:
            same = ImageChops.difference(ref, crop.resize(ref.size))
            flipped = ImageChops.difference(ref, crop.rotate(180).resize(ref.size))
            self.assertLess(ImageStat.Stat(same).sum[0], ImageStat.Stat(flipped).sum[0])

    @unittest.skipUnless(HAS_PDFIUM, 'pypdfium2 か Pillow が無い')
    def test_stamp_keeps_rotation_of_stamp_page(self):
        # 印のページ自体に /Rotate があると、以前は回転を無視して重ねていた
        rotated = self.folder/'stamp90.pdf'
        self.assertEqual(self.run_script('pdf_ops.py', 'rotate', self.FILES/'stamp_confidential.pdf', rotated,
                                         '--degrees', '90').returncode, 0)
        out = self.folder/'stamped.pdf'
        r = self.run_script('pdf_ops.py', 'stamp', self.FILES/'mixed_orientation.pdf', out,
                            '--stamp', rotated, '--pages', '1')
        self.assertEqual(r.returncode, 0, r.stderr)
        _, (x0, y0, x1, y1) = self.red_box(self.pngs(out, '30', 3)[0])
        self.assertGreater(y1 - y0, x1 - x0)  # 印単体の見た目どおり縦書き

    def test_to_pdf_failure_keeps_no_stale_success(self):
        # 以前は出力先に前回の PDF が残っていると、変換に失敗しても終了コード0でそのパスを返した
        bad = self.folder/'bad.docx'
        bad.write_bytes(b'PK\x03\x04broken')
        stale = self.folder/'bad.pdf'
        stale.write_text('stale')
        result = self.run_script('to_pdf.py', bad)
        if result.returncode == 3:
            self.skipTest('変換エンジンが無い')
        self.assertEqual(result.returncode, 1)
        self.assertEqual(stale.read_text(), 'stale')
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ['bad.docx', 'bad.pdf'])

    def test_to_pdf_decodes_cp932_output(self):
        # 日本語 Windows の PowerShell は cp932 で出力し、以前は読み取りスレッドが落ちて Traceback になった
        to_pdf = load('to_pdf', 'operate-pdf/scripts/to_pdf.py')
        r = to_pdf.run([sys.executable, '-c', 'import sys; sys.stdout.buffer.write("変換失敗".encode("cp932") + b"\\xff")'])
        self.assertEqual(r.returncode, 0)
        self.assertIsInstance(r.stdout, str)


class DrawioPreviewTests(TemporaryCase):
    """アップロード版の draw.io スキル（draw.io を使わない確認用の画像と verify.py）"""
    SCRIPTS = ROOT/'desktop-skills/drawio-diagram/scripts'
    BOX = 'rounded=1;whiteSpace=wrap;html=1;fontSize=14;'

    def drawio(self, name, cells):
        body = ''.join(cells)
        return self.file(name, '<mxfile><diagram name="p"><mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
                               + body + '</root></mxGraphModel></diagram></mxfile>')

    @staticmethod
    def box(cid, label, x, y, style=BOX, w=140, h=60):
        return (f'<mxCell id="{cid}" value="{label}" style="{style}" vertex="1" parent="1">'
                f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')

    @staticmethod
    def edge(cid, a, b, style, label=''):
        return (f'<mxCell id="{cid}" value="{label}" style="edgeStyle=orthogonalEdgeStyle;html=1;labelBackgroundColor=none;fontSize=12;{style}" '
                f'edge="1" parent="1" source="{a}" target="{b}"><mxGeometry relative="1" as="geometry"/></mxCell>')

    def run_script(self, name, *args):
        r = subprocess.run([sys.executable, str(self.SCRIPTS/name), *map(str, args)], capture_output=True, text=True,
                           encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        return r.returncode, r.stdout + r.stderr

    def groups(self, src):
        code, log = self.run_script('render_preview.py', src, '-o', self.folder/'p')
        self.assertEqual(code, 0, log)
        import xml.etree.ElementTree as ET
        ns = '{http://www.w3.org/2000/svg}'
        root = ET.parse(self.folder/'p-1.svg').getroot()
        return {g.get('data-cell-id'): g for g in root.iter(ns + 'g') if g.get('data-cell-id')}, ns, log

    def text_box(self, group, ns):
        img = next(group.iter(ns + 'image'))
        return tuple(float(img.get(k)) for k in ('x', 'y', 'width', 'height'))

    def test_shared_files_are_the_same_as_the_cli_version(self):
        for rel in ('scripts/check_drawio.py', 'scripts/check_layout.py', 'scripts/layout_from_spec.py',
                    'scripts/layout_sequence.py', 'references/composition.md', 'references/drawio-xml.md',
                    'references/spec-format.md', 'references/spec-sequence.md'):
            self.assertEqual((self.SCRIPTS.parent/rel).read_bytes(), (DRAWIO/rel).read_bytes(), rel)

    def test_labels_sit_beside_the_line(self):
        src = self.drawio('a.drawio', [
            self.box('a', '送信', 0, 0), self.box('b', '受信', 300, 0), self.box('c', '記録', 0, 200),
            self.edge('h', 'a', 'b', 'exitX=1;exitY=0.5;entryX=0;entryY=0.5;verticalAlign=bottom;spacingBottom=2;', '要求'),
            self.edge('v', 'a', 'c', 'exitX=0.5;exitY=1;entryX=0.5;entryY=0;align=left;spacingLeft=6;', '保存')])
        g, ns, _ = self.groups(src)
        x, y, w, h = self.text_box(g['h'], ns)
        self.assertLessEqual(y + h, 30)            # 横線（y=30）の上
        self.assertAlmostEqual(x + w / 2, 220, delta=2)
        self.assertGreaterEqual(self.text_box(g['v'], ns)[0], 74)   # 縦線（x=70）の右

    def test_frame_title_is_top_left(self):
        src = self.drawio('f.drawio', [self.box(
            'f', '制御基板', 0, 0, self.BOX + 'container=1;verticalAlign=top;align=left;spacingTop=6;spacingLeft=12;', 400, 200)])
        g, ns, _ = self.groups(src)
        x, y, _, h = self.text_box(g['f'], ns)
        self.assertAlmostEqual(x, 14, delta=1)
        self.assertLess(y + h, 40)

    def test_route_guess_is_reported_only_when_ports_are_missing(self):
        boxes = [self.box('a', 'A', 0, 0), self.box('b', 'B', 300, 200)]
        port = 'exitX=1;exitY=0.5;entryX=0;entryY=0.5;'
        g, ns, log = self.groups(self.drawio('z.drawio', boxes + [self.edge('e', 'a', 'b', port)]))
        self.assertNotIn('推測', log)
        self.assertIn('L 220.0 30.0 L 220.0 230.0', next(g['e'].iter(ns + 'path')).get('d'))
        self.assertIn('推測', self.groups(self.drawio('y.drawio', boxes + [self.edge('e', 'a', 'b', '')]))[2])

    def test_verify_reports_errors_and_changes(self):
        port = 'exitX=1;exitY=0.5;entryX=0;entryY=0.5;'
        old = [self.box('a', 'A', 20, 20), self.box('b', 'B', 460, 20), self.edge('e', 'a', 'b', port)]
        base = self.drawio('old.drawio', old)
        bad = self.drawio('bad.drawio', old + [self.box('c', 'C', 240, 20)])
        code, log = self.run_script('verify.py', bad, '--base', base)
        self.assertEqual(code, 1, log)
        self.assertIn('THROUGH', log)
        self.assertFalse((self.folder/'bad-1.png').exists())
        good = self.drawio('good.drawio', old + [self.box('c', 'C', 240, 140)])
        code, log = self.run_script('verify.py', good, '--base', base)
        self.assertIn(code, (0, 4), log)   # 4 は PNG を描く道具（Pillow など）が無い環境
        self.assertIn('足した: c「C」', log)
        self.assertIn('変えた: なし', log)

    @unittest.skipUnless(importlib.util.find_spec('PIL'), 'Pillow が無い')
    def test_png_draws_text_shapes_and_dashes(self):
        src = self.drawio('s.drawio', [
            self.box('d', '記憶域', 0, 0, 'shape=cylinder3;boundedLbl=1;size=12;' + self.BOX, 120, 80),
            self.box('x', '外部', 200, 0, 'whiteSpace=wrap;html=1;dashed=1;strokeColor=#666666;fillColor=#f5f5f5;'),
            self.box('m', 'サーバー', 400, 0, 'shape=mxgraph.networks.server;html=1;verticalLabelPosition=bottom;verticalAlign=top;', 60, 70)])
        code, log = self.run_script('verify.py', src)
        self.assertEqual(code, 0, log)
        self.assertIn('四角で代用', log)
        self.assertTrue((self.folder/'s-1.png').exists())


class DrawioTests(TemporaryCase):
    def generate(self, spec):
        src = self.file('d.spec.json', json.dumps(spec, ensure_ascii=False))
        out = self.folder/'d.drawio'
        r = subprocess.run([sys.executable, str(DRAWIO/'scripts/layout_from_spec.py'), str(src), '-o', str(out)],
                           capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.log = r.stdout + r.stderr
        import xml.etree.ElementTree as ET
        cells = {c.get('id'): c for c in ET.parse(out).getroot().iter('mxCell')}
        return out, cells

    @staticmethod
    def style(cell):
        return dict(p.partition('=')[::2] for p in cell.get('style', '').split(';') if p)

    @staticmethod
    def geo(cells, cid):
        g = cells[cid].find('mxGeometry')
        x, y, w, h = (float(g.get(k, 0)) for k in ('x', 'y', 'width', 'height'))
        parent = cells[cid].get('parent')
        if parent not in ('0', '1'):
            px, py, _, _ = DrawioTests.geo(cells, parent)
            x, y = x + px, y + py
        return x, y, w, h

    def ends(self, cells, eid):
        """線の出口・入口の座標と、経由点"""
        c, st = cells[eid], self.style(cells[eid])
        sx, sy, sw, sh = self.geo(cells, c.get('source'))
        tx, ty, tw, th = self.geo(cells, c.get('target'))
        pts = [(float(p.get('x')), float(p.get('y'))) for p in c.iter('mxPoint') if p.get('as') is None]
        return ((sx + sw * float(st['exitX']), sy + sh * float(st['exitY'])),
                (tx + tw * float(st['entryX']), ty + th * float(st['entryY'])), pts)

    def paths(self, cells):
        """線の id -> 出口から入口までの点の列"""
        out = {}
        for eid, c in cells.items():
            if c.get('edge') == '1':
                start, end, pts = self.ends(cells, eid)
                out[eid] = [start, *pts, end]
        return out

    def crossings(self, cells):
        """線どうしが、どちらの端でもない所で交わっている組"""
        segs = {e: list(zip(p, p[1:])) for e, p in self.paths(cells).items()}
        return [(e1, e2) for e1 in segs for e2 in segs if e1 < e2
                and any(layout_check.cross_point(a, b, p, q) for a, b in segs[e1] for p, q in segs[e2])]

    def test_ports_line_up_with_waypoints(self):
        # 出入口の比率を3桁に丸めていたので、出入口と経由点が 0.4px ずれて線がわずかに斜めに描かれた
        _, cells = self.generate({'layout': 'free', 'nodes': [
            {'id': 'off', 'label': '停止', 'at': [0, 0]},
            {'id': 'idle', 'label': '待機', 'near': {'right_of': 'off', 'gap': 180}},
            {'id': 'run', 'label': '運転', 'near': {'right_of': 'idle', 'gap': 180}},
            {'id': 'err', 'label': '異常', 'near': {'below': 'off', 'gap': 100}}],
            'edges': [{'from': 'off', 'to': 'idle'}, {'from': 'idle', 'to': 'run'},
                      {'from': 'run', 'to': 'idle', 'label': '停止指令'}, {'from': 'idle', 'to': 'off', 'label': '電源OFF'},
                      {'from': 'idle', 'to': 'err', 'label': '異常検出'}, {'from': 'run', 'to': 'err', 'label': '過電流'}]})
        paths = self.paths(cells)
        self.assertTrue(any(len(path) > 2 for path in paths.values()))   # 曲がる線も確かめている
        for eid, path in paths.items():
            for a, b in zip(path, path[1:]):
                self.assertLess(min(abs(a[0] - b[0]), abs(a[1] - b[1])), 0.01, (eid, a, b))

    def test_halfwidth_label_does_not_widen_box_like_fullwidth(self):
        half, full = {'id': 'a', 'label': 'Customer Web Browser'}, {'id': 'b', 'label': '顧客のウェブブラウザ画面'}
        _, cells = self.generate({'nodes': [half]})
        self.assertLess(self.geo(cells, 'a')[2], 200)   # 以前は全角と同じ 14px/字で 304px
        _, cells = self.generate({'nodes': [half, full]})
        self.assertGreaterEqual(self.geo(cells, 'b')[2], 14 * 12)
        self.assertEqual(self.geo(cells, 'a')[2], self.geo(cells, 'b')[2])   # 同じ形の箱は幅をそろえる

    def test_failure_branch_does_not_cross_the_main_flow(self):
        # 失敗側の戻り線が主の流れを横切り、左の外側を大回りしていた。交差を数え落としていたのも直した（2026-12-27）
        names = {'start': '開始', 'input': '入力', 'chk': '形式チェック', 'query': '照会', 'auth': '認証結果', 'home': 'ホーム画面',
                 'log': 'エラーログ記録', 'lock': 'ロック', 'count': '失敗回数を加算', 'end': '終了', 'three': '失敗回数'}
        pos = {'start': [0, 0], 'input': [0, 1], 'chk': [0, 2], 'query': [0, 3], 'auth': [0, 4], 'home': [0, 5],
               'log': [1, 2], 'lock': [1, 3], 'count': [1, 4], 'end': [2, 2], 'three': [2, 4]}
        shape = {'chk': 'decision', 'auth': 'decision', 'three': 'decision'}
        _, cells = self.generate({'layout': 'grid', 'direction': 'TB',
            'nodes': [{'id': k, 'label': v, 'pos': pos[k], 'shape': shape.get(k, 'process')} for k, v in names.items()],
            'edges': [{'from': a, 'to': b, 'label': t} for a, b, t in (
                ('start', 'input', ''), ('input', 'chk', ''), ('chk', 'query', '正常'), ('query', 'auth', ''), ('auth', 'home', '成功'),
                ('chk', 'log', '不正'), ('log', 'input', '形式不正時'), ('auth', 'count', '失敗'), ('count', 'three', ''),
                ('three', 'lock', '3回'), ('three', 'input', 'それ以外'), ('lock', 'log', ''), ('log', 'end', 'ロック時'))]})
        self.assertEqual(self.crossings(cells), [])
        left = min(self.geo(cells, k)[0] for k in names)
        self.assertGreaterEqual(min(x for path in self.paths(cells).values() for x, _ in path), left)

    def test_swimlane_puts_the_next_lane_in_the_same_column(self):
        # レーンをまたぐ作業を1つずつ右の列へ送っていたので、図が 1,848px まで伸びて文字が読めなかった（2026-12-27）
        lanes = {'test': ('open', 'verify', 'close'), 'dev': ('repro', 'fix'), 'rev': ('review',), 'cm': ('build',)}
        chain = ['open', 'repro', 'fix', 'review', 'build', 'verify', 'close']
        _, cells = self.generate({'layout': 'grid', 'groups': [{'id': g, 'label': g, 'kind': 'lane'} for g in lanes],
            'nodes': [{'id': n, 'label': '作業' + n, 'in': g} for g, ns in lanes.items() for n in ns],
            'edges': [{'from': a, 'to': b} for a, b in zip(chain, chain[1:])]})
        centre = {n: self.geo(cells, n)[0] + self.geo(cells, n)[2] / 2 for n in chain}
        for a, b in (('open', 'repro'), ('fix', 'review'), ('review', 'build')):
            self.assertAlmostEqual(centre[a], centre[b], delta=0.6)
        self.assertLess(max(self.geo(cells, g)[2] for g in lanes), 800)
        self.assertEqual(self.crossings(cells), [])

    def test_sequence_break_frame_covers_only_the_failure_steps(self):
        # 「違えば終了」を alt で書くしかなく、成功した後の手順が全部枠に入っていた（2026-12-27）
        _, cells = self.generate({'layout': 'sequence',
            'participants': [{'id': 'tool', 'label': '診断機'}, {'id': 'ecu', 'label': 'エンジン制御ECU'}],
            'steps': [{'from': 'tool', 'to': 'ecu', 'label': '鍵を送る', 'id': 'key'},
                      {'fragment': 'break', 'guard': '鍵が違う', 'steps': [
                          {'from': 'ecu', 'to': 'tool', 'type': 'reply', 'label': '拒否', 'id': 'ng'}]},
                      {'from': 'ecu', 'to': 'tool', 'type': 'reply', 'label': '許可', 'id': 'ok'}]})
        self.assertNotIn('WARN', self.log)   # 枠の中と後ろの両方で、同じ呼び出しに応答してよい
        frame = next(k for k, c in cells.items() if 'shape=umlFrame' in c.get('style', ''))
        _, top, _, height = self.geo(cells, frame)
        self.assertTrue(top < self.ends(cells, 'ng')[0][1] < top + height)
        self.assertGreater(self.ends(cells, 'ok')[0][1], top + height)
        self.assertEqual(self.geo(cells, 'tool')[2], self.geo(cells, 'ecu')[2])   # 見出しの幅をそろえる

    def test_edge_into_box_inside_group_does_not_detour_around_group(self):
        # 枠の見出し帯全体を避けていたので、上の層から下の層の箱へ入る線が枠の横を大回りした
        _, cells = self.generate({'layout': 'free',
            'groups': [{'id': 'app', 'label': 'アプリケーション層', 'at': [0, 0]},
                       {'id': 'rte', 'label': 'RTE', 'near': {'below': 'app', 'gap': 60, 'align': 'start'}}],
            'nodes': [{'id': 's1', 'label': 'エンジン制御SWC', 'in': 'app', 'at': [0, 0]},
                      {'id': 's2', 'label': '診断SWC', 'in': 'app', 'near': {'right_of': 's1'}},
                      {'id': 's3', 'label': '通信SWC', 'in': 'app', 'near': {'right_of': 's2'}},
                      {'id': 'r', 'label': 'RTE', 'in': 'rte', 'at': [0, 0], 'size': [620, 50]}],
            'edges': [{'from': 's1', 'to': 'r'}, {'from': 's2', 'to': 'r'}, {'from': 's3', 'to': 'r'}]})
        for eid in ('e_s1_r', 'e_s3_r'):
            start, end, pts = self.ends(cells, eid)
            self.assertAlmostEqual(start[0], end[0], delta=0.01)   # まっすぐ下りる
            self.assertFalse(pts)
        gx, _, gw, _ = self.geo(cells, 'rte')
        for eid in ('e_s1_r', 'e_s2_r', 'e_s3_r'):
            for x, _ in self.ends(cells, eid)[2]:
                self.assertTrue(gx < x < gx + gw, eid)   # 枠の外を回らない

    def test_decision_branches_leave_from_different_vertices(self):
        _, cells = self.generate({'layout': 'grid', 'direction': 'TB', 'nodes': [
            {'id': 'in', 'label': '入力'}, {'id': 'chk', 'label': '形式は正しい?', 'shape': 'decision'},
            {'id': 'auth', 'label': '照会'}, {'id': 'log', 'label': 'エラーログ記録'}, {'id': 'lock', 'label': 'ロック'}],
            'edges': [{'from': 'in', 'to': 'chk'}, {'from': 'chk', 'to': 'auth', 'label': 'はい'},
                      {'from': 'chk', 'to': 'log', 'label': 'いいえ'}, {'from': 'auth', 'to': 'lock'},
                      {'from': 'lock', 'to': 'log'}, {'from': 'log', 'to': 'in'}]})
        sides = {(self.style(c)['exitX'], self.style(c)['exitY']) for c in cells.values()
                 if c.get('edge') == '1' and c.get('source') == 'chk'}
        self.assertEqual(len(sides), 2)

    def test_edges_of_different_kinds_do_not_share_a_port(self):
        # 汎化と依存を同じ点から出すと、1本の線が箱の横を通り抜けているように見えた
        _, cells = self.generate({'layout': 'free', 'nodes': [
            {'id': 'base', 'label': 'SensorBase', 'shape': 'class', 'methods': ['+ read(): int32_t'], 'at': [200, 0]},
            {'id': 'temp', 'label': 'TempSensor', 'shape': 'class', 'near': {'below': 'base', 'gap': 100, 'align': 'start'}},
            {'id': 'pres', 'label': 'PressureSensor', 'shape': 'class', 'near': {'right_of': 'temp', 'gap': 100}},
            {'id': 'adc', 'label': 'AdcDriver', 'shape': 'class', 'near': {'below': 'temp', 'gap': 100}}],
            'edges': [{'from': 'temp', 'to': 'base', 'kind': 'inherit'}, {'from': 'pres', 'to': 'base', 'kind': 'inherit'},
                      {'from': 'temp', 'to': 'adc', 'kind': 'depend'}, {'from': 'pres', 'to': 'adc', 'kind': 'depend'}]})
        a, b = self.ends(cells, 'e_pres_base')[0], self.ends(cells, 'e_pres_adc')[0]
        self.assertGreater(abs(a[0] - b[0]) + abs(a[1] - b[1]), 5)

    def test_three_branches_use_three_vertices(self):
        # 相手が全部右下にあると候補が右・下だけになり、3本目が使用済みの頂点から出ていた（Codex の指摘）
        _, cells = self.generate({'layout': 'free', 'nodes': [
            {'id': 'a', 'label': '種別?', 'shape': 'decision', 'at': [0, 0]},
            {'id': 'b', 'label': 'B', 'at': [300, 300]}, {'id': 'c', 'label': 'C', 'at': [480, 300]},
            {'id': 'd', 'label': 'D', 'at': [660, 300]}],
            'edges': [{'from': 'a', 'to': t, 'label': t} for t in ('b', 'c', 'd')]})
        exits = [(self.style(c)['exitX'], self.style(c)['exitY']) for c in cells.values()
                 if c.get('edge') == '1' and c.get('source') == 'a']
        self.assertEqual(len(set(exits)), 3, exits)

    def test_bidirectional_edge_does_not_share_port_with_one_way_edge(self):
        # both を見た目の比較に入れていなかったので、分岐前の共通部分に逆向きの矢印が載った（Codex の指摘）
        _, cells = self.generate({'layout': 'free', 'nodes': [
            {'id': 'a', 'label': 'A', 'at': [0, 100]}, {'id': 'b', 'label': 'B', 'at': [400, 0]},
            {'id': 'c', 'label': 'C', 'at': [400, 200]}],
            'edges': [{'from': 'a', 'to': 'b'}, {'from': 'a', 'to': 'c', 'both': True}]})
        self.assertNotEqual(self.ends(cells, 'e_a_b')[0], self.ends(cells, 'e_a_c')[0])

    def test_two_labeled_edges_into_one_box_keep_separate_arrowheads(self):
        # 状態遷移の「リセット」と「電源ON」が矢じりを共有し、どちらの遷移か見分けられなかった
        _, cells = self.generate({'layout': 'free', 'nodes': [
            {'id': 'off', 'label': '停止', 'shape': 'state', 'at': [0, 0]},
            {'id': 'idle', 'label': '待機', 'shape': 'state', 'near': {'right_of': 'off', 'gap': 180}},
            {'id': 'err', 'label': '異常', 'shape': 'state', 'near': {'below': 'idle', 'gap': 140}}],
            'edges': [{'from': 'off', 'to': 'idle', 'label': '電源ON'}, {'from': 'err', 'to': 'idle', 'label': 'リセット'},
                      {'from': 'idle', 'to': 'err', 'label': '異常検出'}]})
        self.assertNotEqual(self.ends(cells, 'e_off_idle')[1], self.ends(cells, 'e_err_idle')[1])

    def test_odd_sized_diamond_connects_at_its_vertex(self):
        # 中央の出入口まで整数に丸めて、幅141のひし形の頂点から 0.5px 外れていた（Codex の指摘）
        _, cells = self.generate({'layout': 'free', 'nodes': [
            {'id': 'a', 'label': '?', 'shape': 'decision', 'size': [141, 81], 'at': [0, 0]},
            {'id': 'b', 'label': 'B', 'at': [0, 240]}],
            'edges': [{'from': 'a', 'to': 'b', 'from_side': 'bottom', 'to_side': 'top'}]})
        self.assertEqual(self.style(cells['e_a_b'])['exitX'], '0.5')

    def test_header_with_custom_alignment_is_avoided_as_a_whole_band(self):
        # 見出しを左寄せにした枠でも中央だけを避け、線が左端の見出しの文字を横切っていた（Codex の指摘）
        _, cells = self.generate({'layout': 'free',
            'groups': [{'id': 'g', 'label': 'HEADER TITLE', 'at': [0, 180], 'size': [600, 200],
                        'style': 'align=left;spacingLeft=4;'}],
            'nodes': [{'id': 'a', 'label': 'A', 'at': [0, 0]}, {'id': 'b', 'label': 'B', 'in': 'g', 'at': [0, 0]}],
            'edges': [{'from': 'a', 'to': 'b'}]})
        gx, gy, gw, _ = self.geo(cells, 'g')
        start, end, pts = self.ends(cells, 'e_a_b')
        path = [start] + pts + [end]
        for p, q in zip(path, path[1:]):   # 見出し帯（上端から30px）を縦に横切る線分が無い
            if abs(p[0] - q[0]) < 0.01 and gx < p[0] < gx + gw:
                self.assertFalse(min(p[1], q[1]) < gy + 30 and max(p[1], q[1]) > gy, (p, q))

    def test_header_check_falls_back_to_whole_band_without_title_box(self):
        # 見出しの文字の矩形を SVG から取れないとき、HEADER の検査を黙って省いていた（Codex の指摘）
        doc = self.file('t.drawio', """<mxfile><diagram id="p" name="p"><mxGraphModel><root>
<mxCell id="0"/><mxCell id="1" parent="0"/>
<mxCell id="a" value="A" style="rounded=0;html=1;" vertex="1" parent="1"><mxGeometry x="200" y="0" width="80" height="40" as="geometry"/></mxCell>
<mxCell id="g" value="HEADER" style="swimlane;startSize=30;html=1;" vertex="1" parent="1"><mxGeometry x="0" y="100" width="480" height="200" as="geometry"/></mxCell>
<mxCell id="b" value="B" style="rounded=0;html=1;" vertex="1" parent="g"><mxGeometry x="200" y="80" width="80" height="40" as="geometry"/></mxCell>
<mxCell id="e" style="edgeStyle=none;html=1;" edge="1" parent="1" source="a" target="b"><mxGeometry relative="1" as="geometry"/></mxCell>
</root></mxGraphModel></diagram></mxfile>""")
        svg = self.file('t.svg', """<svg xmlns="http://www.w3.org/2000/svg"><g data-cell-id="a"><rect x="200" y="0" width="80" height="40"/></g>
<g data-cell-id="g"><rect x="0" y="100" width="480" height="200"/><text x="240" y="119" text-anchor="middle">HEADER</text>
<g data-cell-id="b"><rect x="200" y="180" width="80" height="40"/></g></g>
<g data-cell-id="e"><path d="M 240 40 L 240 180" fill="none"/></g></svg>""")
        r = subprocess.run([sys.executable, str(DRAWIO/'scripts/check_layout.py'), str(doc), str(svg)],
                           capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('HEADER   線「e」', r.stdout)

    def test_sequence_texts_keep_clear_of_lines_above_and_lifelines(self):
        # 条件の文字が人型の参加者のライフラインに触れ、2行の文字がすぐ上の線や条件の文字に詰まっていた（2026-12-27）
        two = lambda i, text: {'from': 'a', 'to': 'b', 'type': 'async', 'label': text, 'id': i}
        _, cells = self.generate({'layout': 'sequence',
            'participants': [{'id': 'a', 'label': '利用者', 'shape': 'actor'}, {'id': 'b', 'label': 'Webアプリ'}],
            'steps': [two('m1', '在庫を<br>確認する'), two('m2', '注文を<br>確定する'), {'fragment': 'alt', 'operands': [
                {'guard': '在庫あり', 'steps': [two('m3', '注文<br>完了')]}, {'guard': '在庫なし', 'steps': [two('m4', '在庫<br>切れ')]}]}]})
        x, y, w, _ = self.geo(cells, 'a')
        line = {k: y + float(self.style(cells[k])['exitDy']) for k in ('m1', 'm2', 'm3', 'm4')}
        guards = [self.geo(cells, k) for k in ('frag1__g0', 'frag1__g1')]
        self.assertEqual(guards[0][0], guards[1][0])
        self.assertGreaterEqual(guards[0][0], x + w / 2 + 10)
        self.assertGreaterEqual(line['m2'] - line['m1'], 2 * 17 + 6)
        for (_, gy, _, gh), k in zip(guards, ('m3', 'm4')):
            self.assertGreaterEqual(line[k] - (gy + gh), 2 * 17 + 6)

    def test_sequence_condition_text_gets_room_or_a_warning(self):
        # 10字を超える条件が右隣の縦の線に重なり、どの検査にも掛からなかった（2026-12-27）
        def draw(guard, steps):
            return self.generate({'layout': 'sequence',
                'participants': [{'id': i, 'label': i} for i in ('a', 'b', 'c')],
                'steps': [{'from': 'a', 'to': 'b', 'label': '頼む'}, {'fragment': 'opt', 'guard': guard, 'steps': steps}]})[1]
        reply = [{'from': 'b', 'to': 'a', 'type': 'reply', 'label': '返す'}]
        own = [{'from': 'b', 'to': 'b', 'type': 'async', 'label': '再計算'}]
        for steps, left, right in ((reply, 'a', 'b'), (own, 'b', 'c')):
            cells = draw('書き込み失敗で再送が必要な時', steps)   # 14字
            self.assertNotIn('WARN', self.log)
            lines = {k: self.geo(cells, k)[0] + self.geo(cells, k)[2] / 2 for k in (left, right)}
            gx = self.geo(cells, 'frag1__g0')[0]
            width = layout_check.text_width('[書き込み失敗で再送が必要な時]', 12)   # 条件の文字は 12px
            self.assertGreater(gx, lines[left] + 5)
            self.assertLess(gx + width, lines[right] - 5)
        draw('ブロックの数だけ繰り返す（最大4095回）', reply)
        self.assertIn('縦の線に重なる', self.log)

    def _layout(self, cells_xml, svg_body, page=''):
        doc = self.file('m.drawio', f'<mxfile><diagram id="p" name="p"><mxGraphModel{page}><root>'
                        '<mxCell id="0"/><mxCell id="1" parent="0"/>' + cells_xml + '</root></mxGraphModel></diagram></mxfile>')
        svg = self.file('m.svg', '<svg xmlns="http://www.w3.org/2000/svg">' + svg_body + '</svg>')
        return subprocess.run([sys.executable, str(DRAWIO/'scripts/check_layout.py'), str(doc), str(svg)],
                              capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8'))

    @staticmethod
    def _box(cid, x, y, w, h):
        return (f'<mxCell id="{cid}" value="{cid.upper()}" style="rounded=0;html=1;" vertex="1" parent="1">'
                f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>',
                f'<g data-cell-id="{cid}"><rect x="{x}" y="{y}" width="{w}" height="{h}"/></g>')

    def test_through_reports_how_far_to_move_the_box(self):
        # diagram-design に倣い、突き抜けの指摘に「箱をどちらへ何 px 動かせば外れるか」を付ける（2026-12-17）
        parts = [self._box('a', 0, 0, 80, 40), self._box('c', 300, 0, 80, 40), self._box('x', 140, 0, 60, 40)]
        cells = ''.join(c for c, _ in parts) + '<mxCell id="e" style="html=1;" edge="1" parent="1" source="a" target="c"><mxGeometry relative="1" as="geometry"/></mxCell>'
        svg = ''.join(g for _, g in parts) + '<g data-cell-id="e"><path d="M 80 20 L 300 20" fill="none"/></g>'
        r = self._layout(cells, svg)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('THROUGH  線「e」が箱「x」', r.stdout)
        self.assertIn('上へ 25px か下へ 25px', r.stdout)

    def test_port_and_corner_are_warnings_and_shared_point_is_not(self):
        # 同じ辺に寄った2本の端と角に付いた端は WARN（終了コード 0）。1点から分かれる線は対象外
        parts = [self._box('a', 0, 0, 80, 40), self._box('b', 120, 0, 80, 40), self._box('t', 60, 200, 80, 40)]
        cells = ''.join(c for c, _ in parts) + ''.join(
            f'<mxCell id="{e}" style="html=1;" edge="1" parent="1" source="{s}" target="t"><mxGeometry relative="1" as="geometry"/></mxCell>'
            for e, s in (('e1', 'a'), ('e2', 'b')))
        svg = ''.join(g for _, g in parts) + (
            '<g data-cell-id="e1"><path d="M 40 40 L 40 180 L 65 180 L 65 194" fill="none"/></g>'
            '<g data-cell-id="e2"><path d="M 160 40 L 160 170 L 72 170 L 72 194" fill="none"/></g>')
        r = self._layout(cells, svg)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('WARN   [p] PORT     線「e1」と「e2」が箱「t」の上の辺で 7px', r.stdout)
        self.assertIn('CORNER   線「e1」の端が箱「t」の角から 5px', r.stdout)
        svg2 = svg.replace('L 72 194', 'L 65 194').replace('L 72 170', 'L 65 170')
        r2 = self._layout(cells, svg2)
        self.assertNotIn('PORT', r2.stdout)

    def _draw(self, boxes, edges=(), frames=(), page=''):
        """箱 (id, x, y, 幅, 高さ[, ラベルの矩形]) と線 (id, 元, 先, 経路[, ラベルの矩形]) から図を作って検査する。枠は箱と同じ形"""
        cells = svg = ''
        for cid, x, y, w, h, *lb in (*frames, *boxes):
            style = 'rounded=1;html=1;verticalAlign=top;container=1;' if (cid, x, y, w, h) in frames else 'whiteSpace=wrap;html=1;'
            parent = next((f[0] for f in frames if f[0] != cid and f[1] < x and f[2] < y and x + w < f[1] + f[3] and y + h < f[2] + f[4]), '1')
            px, py = next(((f[1], f[2]) for f in frames if f[0] == parent), (0, 0))
            cells += (f'<mxCell id="{cid}" value="{cid}" style="{style}" vertex="1" parent="{parent}">'
                      f'<mxGeometry x="{x - px}" y="{y - py}" width="{w}" height="{h}" as="geometry"/></mxCell>')
            svg += f'<g data-cell-id="{cid}"><rect x="{x}" y="{y}" width="{w}" height="{h}"/>{self._label(*lb)}</g>'
        for eid, a, b, d, *lb in edges:
            cells += (f'<mxCell id="{eid}" value="{"文字" if lb else ""}" style="html=1;" edge="1" parent="1" source="{a}" target="{b}">'
                      '<mxGeometry relative="1" as="geometry"/></mxCell>')
            svg += f'<g data-cell-id="{eid}"><path d="{d}" fill="none"/>{self._label(*lb)}</g>'
        return self._layout(cells, svg, page)

    @staticmethod
    def _label(box=None):
        return '<switch><image x="{}" y="{}" width="{}" height="{}"/></switch>'.format(*box) if box else ''

    def test_parts_attached_to_a_line_are_checked_where_they_are_drawn(self):
        # 番号と説明を線の子にすると、箱を動かしても線に付いてくる。位置は線の中点からのずれなので SVG に描かれた所で見る。
        # draw.io で人が線に足したラベル（大きさの無い線の子）は「幅か高さが 0 以下」で落ちていた（2026-12-27）
        boxes = [self._box('a', 0, 100, 100, 60), self._box('b', 40, 40, 100, 60), self._box('c', 180, 20, 100, 60)]
        cells = (boxes[0][0] + boxes[2][0] + '<mxCell id="g" value="枠" style="rounded=1;html=1;verticalAlign=top;container=1;" vertex="1" parent="1">'
                 '<mxGeometry x="360" y="60" width="180" height="140" as="geometry"/></mxCell>' + boxes[1][0].replace('parent="1"', 'parent="g"')
                 + '<mxCell id="e" style="html=1;" edge="1" parent="1" source="a" target="b"><mxGeometry relative="1" as="geometry"/></mxCell>')
        shapes = (boxes[0][1] + boxes[2][1] + '<g data-cell-id="g"><rect x="360" y="60" width="180" height="140"/>'
                  '<g data-cell-id="b"><rect x="400" y="100" width="100" height="60"/></g></g>')

        def draw(*parts):   # 線は (100, 130) から (400, 130)
            add = svg = ''
            for cid, x, y, w, h in parts:
                add += (f'<mxCell id="{cid}" value="1" style="text;html=1;" vertex="1" connectable="0" parent="e">'
                        f'<mxGeometry width="{w}" height="{h}" relative="1" as="geometry"><mxPoint x="{x - 250}" y="{y - 130}" as="offset"/>'
                        '</mxGeometry></mxCell>')
                svg += f'<g data-cell-id="{cid}"><rect x="{x}" y="{y}" width="{w}" height="{h}"/>{self._label((x, y, w, h))}</g>'
            r = self._layout(cells + add, shapes + f'<g data-cell-id="e"><path d="M 100 130 L 400 130" fill="none"/>{svg}</g>')
            return r.returncode, r.stdout

        def structure():
            return subprocess.run([sys.executable, str(DRAWIO/'scripts/check_drawio.py'), str(self.folder/'m.drawio')],
                                  capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8')).returncode

        code, out = draw(('n', 170, 91, 28, 28), ('t', 206, 85, 140, 40))
        self.assertEqual((code, structure()), (0, 0), out)
        self.assertNotIn('ERROR', out)
        for part, words in ((('n', 170, 60, 28, 28), '付けた「n」が「c」に 18×20px 重なっている'),
                            (('t', 240, 85, 140, 40), '付けた「t」が枠「g」の辺にまたがっている'),
                            (('t', 206, 110, 140, 40), '線「e」が箱「t」')):
            code, out = draw(part)
            self.assertEqual(code, 1, words)
            self.assertIn(words, out)
        draw(('n', 190, 91, 28, 28), ('t', 206, 85, 140, 40))
        self.assertEqual(structure(), 1)   # 番号と説明が重なっている
        doc = self.file('m.drawio', (self.folder/'m.drawio').read_text(encoding='utf-8').split('<mxCell id="n"')[0]
                        + '<mxCell id="l" value="人が足した" style="edgeLabel;html=1;" vertex="1" connectable="0" parent="e">'
                          '<mxGeometry x="-0.3" relative="1" as="geometry"><mxPoint as="offset"/></mxGeometry></mxCell>'
                          '</root></mxGraphModel></diagram></mxfile>')
        self.assertTrue(doc.exists())
        self.assertEqual(structure(), 0)

    def test_uneven_placement_is_warned_with_the_amount_to_move(self):
        # 線や箱が壊れていなくても、不ぞろいな図が「合格」になっていた（2026-12-27）
        row = lambda *xs: [(f'b{i}', x, 0, 100, 60) for i, x in enumerate(xs)]
        straight = ('e', 'a', 'b', 'M 100 30 L 200 30')
        pair = [('a', 0, 0, 100, 60), ('b', 200, 0, 100, 60)]
        cross = [('a', 0, 0, 100, 60), ('b', 300, 0, 100, 60), ('c', 0, 200, 100, 60), ('d', 300, 200, 100, 60)]
        for kind, text, r in (
                ('ALIGN', '「b」を上へ 6px', self._draw([('a', 0, 0, 100, 60), ('b', 200, 6, 100, 60)])),
                ('GAP', '「b0」–「b1」40px、「b2」–「b3」60px', self._draw(row(0, 140, 280, 440))),
                ('MARGIN', '左 20px・右 80px', self._draw([('a', 20, 50, 100, 60)], frames=[('g', 0, 0, 200, 130)])),
                ('BEND', '「e」はまっすぐ引ける', self._draw(pair, [('e', 'a', 'b', 'M 50 60 L 50 100 L 250 100 L 250 60')])),
                ('CROSS', '「e1」と「e2」が交差', self._draw(cross, [('e1', 'a', 'd', 'M 100 50 L 300 210'), ('e2', 'c', 'b', 'M 100 210 L 300 50')])),
                ('FAR', '線から 40px 離れている', self._draw(pair, [(*straight, (130, 70, 30, 17))])),
                ('PAGE', 'はみ出している', self._draw([('a', 0, 0, 100, 60), ('b', 1200, 0, 100, 60)],
                                              page=' pageWidth="1169" pageHeight="827"'))):
            with self.subTest(kind):
                self.assertEqual(r.returncode, 0, r.stdout)
                self.assertRegex(r.stdout, rf'(?m)^WARN +\[p\] {kind} .*{re.escape(text)}')
        clean = self._draw([('a', 0, 0, 100, 60), ('b', 200, 0, 100, 60)], [(*straight, (135, 11, 30, 17))])
        self.assertNotIn('WARN', clean.stdout)

    def test_text_out_of_its_box_and_label_on_a_frame_are_errors(self):
        for kind, text, r in (
                ('OVERFLOW', '文字の高さ 51px', self._draw([('a', 0, 0, 100, 40, (5, -5, 90, 51))])),
                ('LABEL', '枠「g」の辺にまたがっている', self._draw(
                    [('a', 0, 60, 100, 60), ('b', 320, 60, 100, 60)],
                    [('e', 'a', 'b', 'M 100 90 L 320 90', (240, 71, 40, 17))], frames=[('g', 260, 0, 220, 160)]))):
            with self.subTest(kind):
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertRegex(r.stdout, rf'(?m)^ERROR +\[p\] {kind} .*{re.escape(text)}')

    def test_line_glued_to_its_own_box_is_found(self):
        # 右辺どうしをつなぐ線が、自分の箱の縁に貼り付いて走っても見つからなかった（2026-12-27）
        boxes = [('a', 0, 0, 200, 40), ('b', 0, 100, 200, 40)]
        r = self._draw(boxes, [('e', 'a', 'b', 'M 200 10 L 200 130')])
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('TOUCH    線「e」が接続先の箱「a」の縁に沿って', r.stdout)
        r = self._draw(boxes, [('e', 'a', 'b', 'M 200 20 L 240 20 L 240 120 L 206 120')])
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_offset_is_found_in_a_drawing_without_rectangles(self):
        # 四角い箱が1つも無い図（ピラミッドなど）は、座標を対応づけられずに終了コード 2 で止まっていた（2026-12-27）
        r = self._layout(
            '<mxCell id="t" value="T" style="triangle;direction=north;html=1;" vertex="1" parent="1"><mxGeometry x="100" y="0" width="200" height="90" as="geometry"/></mxCell>'
            '<mxCell id="z" value="Z" style="shape=trapezoid;html=1;" vertex="1" parent="1"><mxGeometry x="0" y="90" width="400" height="90" as="geometry"/></mxCell>',
            '<g data-cell-id="t"><path d="M 100 90 L 200 0 L 300 90 Z" fill="#dae8fc"/></g>'
            '<g data-cell-id="z"><path d="M 0 180 L 100 90 L 300 90 L 400 180 Z" fill="#dae8fc"/></g>')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_corner_is_measured_on_the_side_the_line_is_on(self):
        # 右の辺の上から 10px に付いた線を、上の辺の角から 0px と数えていた。細い活性区間は端に付くのが正しい（2026-12-27）
        boxes = [('a', 0, 0, 100, 60), ('b', 200, 0, 100, 60)]
        self.assertNotIn('CORNER', self._draw(boxes, [('e', 'a', 'b', 'M 100 10 L 194 10')]).stdout)
        self.assertIn('角から 4px', self._draw(boxes, [('e', 'a', 'b', 'M 100 4 L 194 4')]).stdout)
        bars = [('a', 0, 0, 10, 60), ('b', 200, 0, 10, 60)]
        self.assertNotIn('CORNER', self._draw(bars, [('e', 'a', 'b', 'M 10 0 L 194 0')]).stdout)

    def test_verify_writes_the_png_only_when_every_check_passes(self):
        verify = load('drawio_verify', 'drawio-diagram/scripts/verify.py')
        ok = {'check_drawio.py': (0, ''), 'svg': (0, 'OK     p-1.svg'), 'check_layout.py': (0, ''), 'png': (0, 'OK     p-1.png')}
        for changed, expected, png in (({}, 0, True), ({'check_layout.py': (1, 'ERROR')}, 1, False), ({'check_drawio.py': (1, 'ERROR')}, 1, False),
                                       ({'check_drawio.py': (2, '')}, 2, False), ({'svg': (3, '')}, 3, False), ({'svg': (1, '')}, 5, False),
                                       ({'check_layout.py': (2, '')}, 2, False), ({'png': (1, '')}, 5, True)):
            results, called = {**ok, **changed}, []

            def call(script, *args):
                name = args[args.index('-f') + 1] if '-f' in args else script
                called.append(name)
                return results[name]
            with self.subTest(changed), patch.object(verify, 'call', call), patch.object(sys, 'argv', ['verify.py', 'p.drawio']), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(verify.main(), expected)
                self.assertEqual('png' in called, png)

    def test_verify_with_a_base_judges_only_what_was_changed(self):
        # 人が直した図の更新で、直す前からある指摘を消そうとして、頼まれていない線まで変えていた（2026-12-27）
        verify = load('drawio_verify', 'drawio-diagram/scripts/verify.py')
        cell = ('<mxCell id="{}" value="{}" style="{}" vertex="1" parent="1">'
                '<mxGeometry x="{}" y="0" width="80" height="40" as="geometry"/></mxCell>')
        doc = lambda name, *cells: self.file(name, '<mxfile><diagram id="p" name="p"><mxGraphModel><root><mxCell id="0"/>'
            '<mxCell id="1" parent="0"/>' + ''.join(cell.format(*c) for c in cells) + '</root></mxGraphModel></diagram></mxfile>')
        base = doc('base.drawio', ('a', 'A', 'html=1;rounded=1;', '0'), ('b', 'B', 'html=1;', '100'), ('c', 'C', 'html=1;', '200'))
        new = doc('new.drawio', ('a', 'A', 'rounded=1;html=1;', '0'), ('b', 'B', 'html=1;', '140'),
                  ('d', '&lt;b&gt;D&lt;/b&gt;&lt;br&gt;補足', 'html=1;', '300'))
        # draw.io は、0 の座標を省いて保存する。開いて保存しただけの部品を「変えた」にしない
        new.write_text(new.read_text(encoding='utf-8').replace(' x="0"', '').replace('width="80"', 'width="80.0"'), encoding='utf-8')
        for extra, expected in (('', 0), ('\nERROR  [p] THROUGH  線「f」が箱「b」を突き抜けている', 1)):
            def call(script, src, *args):
                if '-f' in args:
                    return 0, 'OK     p-1.' + args[args.index('-f') + 1]
                if script == 'check_drawio.py':
                    return 0, 'ページ 1 / ERROR 0 件 / WARN 0 件'
                return 1, 'ERROR  [p] JOG      線「e」に小さな段差がある' + (extra if src == str(new) else '')
            out = io.StringIO()
            with patch.object(verify, 'call', call), contextlib.redirect_stdout(out), \
                    patch.object(sys, 'argv', ['verify.py', str(new), '--base', str(base)]):
                self.assertEqual(verify.main(), expected)
            self.assertEqual('\nERROR' in '\n' + out.getvalue(), bool(extra))
            for words in ('直す前から: ERROR  [p] JOG      線「e」に小さな段差がある', '足した: d「D 補足」', '変えた: b「B」 の位置・大きさ', '消した: c「C」'):
                self.assertIn(words + '\n', out.getvalue())

    def test_export_rejects_page_beyond_page_count(self):
        # draw.io はページ数を超える番号でも黙って1ページ目を書き出す
        out, _ = self.generate({'nodes': [{'id': 'a', 'label': 'A'}]})
        r = subprocess.run([sys.executable, str(DRAWIO/'scripts/export_drawio.py'), str(out), '--page', '3',
                            '--exe', sys.executable], capture_output=True, text=True, encoding='utf-8',
                           env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        self.assertEqual(r.returncode, 2, r.stdout)

    def test_export_launches_on_linux_as_root_without_display(self):
        # root で --no-sandbox が無いと draw.io が起動直後に落ち、終了コード 4（権限の制限）で止まっていた
        export = load('export_drawio', 'drawio-diagram/scripts/export_drawio.py')
        env = {k: v for k, v in os.environ.items() if k not in ('DISPLAY', 'WAYLAND_DISPLAY')}
        with patch.object(export.platform, 'system', return_value='Linux'), \
                patch.object(export.os, 'geteuid', return_value=0, create=True), \
                patch.dict(export.os.environ, env, clear=True), \
                patch.object(export.shutil, 'which', return_value='/usr/bin/xvfb-run'):
            pre, post = export.launcher('/opt/drawio/drawio')
        self.assertEqual(pre, ['xvfb-run', '-a', '/opt/drawio/drawio'])
        self.assertEqual(post, ['--no-sandbox'])
        with patch.object(export.platform, 'system', return_value='Windows'):
            self.assertEqual(export.launcher('draw.io.exe'), (['draw.io.exe'], []))

    def test_header_check_flags_only_lines_over_the_title(self):
        export = load('export_drawio', 'drawio-diagram/scripts/export_drawio.py')
        exe = export.find_exe(None)
        if not exe:
            self.skipTest('draw.io が無い')
        doc = self.file('h.drawio', """<mxfile><diagram id="p" name="p"><mxGraphModel><root>
<mxCell id="0"/><mxCell id="1" parent="0"/>
<mxCell id="top1" value="A" style="rounded=0;html=1;" vertex="1" parent="1"><mxGeometry x="40" y="0" width="80" height="40" as="geometry"/></mxCell>
<mxCell id="top2" value="B" style="rounded=0;html=1;" vertex="1" parent="1"><mxGeometry x="200" y="0" width="80" height="40" as="geometry"/></mxCell>
<mxCell id="g" value="見出し" style="swimlane;startSize=30;html=1;" vertex="1" parent="1"><mxGeometry x="0" y="100" width="480" height="160" as="geometry"/></mxCell>
<mxCell id="in1" value="C" style="rounded=0;html=1;" vertex="1" parent="g"><mxGeometry x="40" y="80" width="80" height="40" as="geometry"/></mxCell>
<mxCell id="in2" value="D" style="rounded=0;html=1;" vertex="1" parent="g"><mxGeometry x="200" y="80" width="80" height="40" as="geometry"/></mxCell>
<mxCell id="ok" style="edgeStyle=none;html=1;exitX=0.5;exitY=1;entryX=0.5;entryY=0;" edge="1" parent="1" source="top1" target="in1"><mxGeometry relative="1" as="geometry"/></mxCell>
<mxCell id="ng" style="edgeStyle=none;html=1;exitX=0.5;exitY=1;entryX=0.5;entryY=0;" edge="1" parent="1" source="top2" target="in2"><mxGeometry relative="1" as="geometry"/></mxCell>
</root></mxGraphModel></diagram></mxfile>""")
        svg = self.folder/'h.svg'
        r = subprocess.run([sys.executable, str(DRAWIO/'scripts/export_drawio.py'), str(doc), '-f', 'svg', '-o', str(svg)],
                           capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        if r.returncode == 4:
            self.skipTest('draw.io が起動できない環境')
        self.assertEqual(r.returncode, 0, r.stdout)
        r = subprocess.run([sys.executable, str(DRAWIO/'scripts/check_layout.py'), str(doc), str(svg)],
                           capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        self.assertIn('HEADER   線「ng」', r.stdout)
        self.assertNotIn('線「ok」', r.stdout)


class DevLedgerTests(TemporaryCase):
    SCRIPT = ROOT/'skills/ai-driven-dev/assets/kits/task-ledger/scripts/check_ledger.py'
    HEAD = ('## 検証コマンド\n| 種類 | コマンド |\n|---|---|\n| テスト | `pytest -q` |\n\n'
            '## タスク\n| ID | タスク | 完了条件 | 状態 | 証拠 | コミット |\n|---|---|---|---|---|---|\n')

    def check(self, rows, *extra):
        p = self.file('DEV_TASKS.md', self.HEAD + rows)
        return subprocess.run([sys.executable, str(self.SCRIPT), str(p), *extra],
                              capture_output=True, text=True, encoding='utf-8',
                              env=dict(os.environ, PYTHONIOENCODING='utf-8'))

    def test_closed_ledger_passes(self):
        r = self.check('| T1 | a | b | 完了 | GREEN 3 passed | 3f2a9c1 |\n| T2 | a | b | 中止 | 了承済み |  |\n')
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_open_and_missing_evidence_fail(self):
        for row, msg in [('| T1 | a | b | 進行中 |  |  |\n', '進行中 のまま'),
                         ('| T1 | a | b | 完了 |  | 3f2a9c1 |\n', '証拠が空'),
                         ('| T1 | a | b | 完了 | ok | なし |\n', 'コミットが無い'),
                         ('| T1 | a | b | 保留 |  |  |\n', '理由が空'),
                         ('| T1 | a | b | 済 | ok | 3f2a9c1 |\n', '状態が不正'),
                         ('| T1 | a | b | 完了 | ok |\n', '列数')]:
            with self.subTest(row=row):
                r = self.check(row)
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn(msg, r.stdout)

    def test_repo_checks_commit_exists(self):
        head = subprocess.run(['git', '-C', str(ROOT), 'rev-parse', '--short', 'HEAD'],
                              capture_output=True, text=True).stdout.strip()
        self.assertEqual(self.check('| T1 | a | b | 完了 | ok | %s |\n' % head, '--repo', str(ROOT)).returncode, 0)
        r = self.check('| T1 | a | b | 完了 | ok | 0000000 |\n', '--repo', str(ROOT))
        self.assertEqual(r.returncode, 1)
        self.assertIn('リポジトリに無い', r.stdout)

    def test_review_findings_parsing(self):
        ok = ['| T1 | a | b | 完了 | 応答 < 2秒 | 3f2a9c1 |\n',
              '| T1 | a | b | 完了 | `grep x \\| wc -l` が 0 | 3f2a9c1 |\n',
              '| T1 | a | b | 完了 | ok | 3f2a9c1, 4b5c6d7 |\n']
        for row in ok:
            with self.subTest(row=row):
                self.assertEqual(self.check(row).returncode, 0, self.check(row).stdout)
        r = self.check('| T1 | a | b | 完了 | ok | なし（deadbeef1 予定） |\n')
        self.assertEqual(r.returncode, 1)
        fenced = '```\n| ID | 状態 | 証拠 | コミット |\n|---|---|---|---|\n| X | 済 | | |\n```\n\n'
        p = self.file('DEV_TASKS.md', fenced + self.HEAD + '| T1 | a | b | 完了 | ok | 3f2a9c1 |\n')
        r = subprocess.run([sys.executable, str(self.SCRIPT), str(p)], capture_output=True, text=True,
                           encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_resume_and_bad_repo(self):
        rows = '| T1 | a | b | 完了 | ok | 3f2a9c1 |\n| T2 | a | b | 未着手 |  |  |\n'
        self.assertEqual(self.check(rows).returncode, 1)
        self.assertEqual(self.check(rows, '--resume').returncode, 0)
        self.assertEqual(self.check(rows, '--repo', str(self.folder)).returncode, 2)

    def test_no_commit_mode(self):
        row = '| T1 | a | b | 完了 | GREEN 3 passed | なし |\n'
        self.assertEqual(self.check(row).returncode, 1)
        self.assertEqual(self.check(row, '--no-commit').returncode, 0)

    def test_changed_files_column(self):
        head = self.HEAD.replace('| 状態 | 証拠 |', '| 状態 | 変更ファイル | 証拠 |').replace('|---|---|---|---|---|---|', '|---|---|---|---|---|---|---|')
        p = self.file('DEV_TASKS.md', head + '| T1 | a | b | 完了 | app.py | ok | なし |\n| 〔T2〕 | 〔〕 | 〔〕 | 未着手 | | | なし |\n')
        run = lambda: subprocess.run([sys.executable, str(self.SCRIPT), str(p), '--no-commit'], capture_output=True,
                                     text=True, encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        self.assertEqual(run().returncode, 0, run().stdout)
        p.write_text(head + '| T1 | a | b | 完了 |  | ok | なし |\n', encoding='utf-8')
        self.assertIn('変更ファイルが空', run().stdout)

    def test_no_task_table_is_usage_error(self):
        p = self.file('x.md', '# 台帳\n')
        r = subprocess.run([sys.executable, str(self.SCRIPT), str(p)], capture_output=True, text=True,
                           encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        self.assertEqual(r.returncode, 2, r.stdout)


class DevReviewLogTests(TemporaryCase):
    SCRIPT = ROOT/'skills/ai-driven-dev/assets/kits/review-log/scripts/check_review_log.py'
    HEAD = '| ID | 対象 | 指摘 | 対応 | 状態 |\n|---|---|---|---|---|\n'

    def check(self, text):
        p = self.file('REVIEW_LOG.md', text)
        return subprocess.run([sys.executable, str(self.SCRIPT), str(p)], capture_output=True, text=True,
                              encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8'))

    def test_template_passes(self):
        r = subprocess.run([sys.executable, str(self.SCRIPT), str(ROOT/'skills/ai-driven-dev/assets/kits/review-log/REVIEW_LOG.md')],
                           capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_states(self):
        ok = self.HEAD + '| R1-1 | plan | 外して | DEV_PLAN:表 C1 を不採用に | 対応済み |\n| R1-2 | plan | 後で | 理由: 次の版で。了承済み | 見送り |\n'
        self.assertEqual(self.check(ok).returncode, 0)
        for row, msg in [('| R1-1 | plan | 外して |  | 未対応 |\n', '未対応 のまま'),
                         ('| R1-1 | plan | 外して |  | 確認待ち |\n', '確認待ち のまま'),
                         ('| R1-1 | plan | 外して |  | 対応済み |\n', '対応が空'),
                         ('| R1-1 | plan | 外して | x | 済 |\n', '状態が不正')]:
            with self.subTest(row=row):
                r = self.check(self.HEAD + row)
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn(msg, r.stdout)

    def test_multiple_rounds_and_duplicates(self):
        r1 = '## R1\n' + self.HEAD + '| R1-1 | a | b | c | 対応済み |\n\n## R2\n' + self.HEAD + '| R2-1 | a | b |  | 未対応 |\n'
        self.assertEqual(self.check(r1).returncode, 1)
        dup = self.HEAD + '| R1-1 | a | b | c | 対応済み |\n| R1-1 | a | b | c | 対応済み |\n'
        self.assertIn('重複', self.check(dup).stdout)
        self.assertEqual(self.check('# なし\n').returncode, 2)

    def test_placeholder_by_id_only(self):
        # 指摘の文面に〔が含まれていても、ID が埋まっていれば数える
        r = self.check(self.HEAD + '| R1-1 | a | 〔〕の書き方が分からない |  | 未対応 |\n| 〔R1-2〕 | 〔〕 | 〔〕 | | 未対応 |\n')
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('R1-1 が 未対応 のまま', r.stdout)
        self.assertNotIn('R1-2', r.stdout)
        selfrev = '## S1 自己レビュー\n' + self.HEAD + '| S1-1 | SKILL.md | 完了条件が曖昧 | 手順3を修正 | 対応済み |\n'
        self.assertEqual(self.check(selfrev).returncode, 0)


class ManualTestSheetTests(TemporaryCase):
    SHEET = ROOT/'skills/manual-test-sheet/scripts/sheet.py'

    def sheet(self, *args):
        return subprocess.run([sys.executable, str(self.SHEET), *map(str, args)],
                              capture_output=True, text=True, encoding='utf-8',
                              env=dict(os.environ, PYTHONIOENCODING='utf-8'))

    def round1(self, t01='NG', memo='落ちた'):
        return self.file('r1.md', '# 確認シート 第1回\n\n返し方: 結果に OK / NG を入れる\n\n'
                         '**スモーク（S-）を先に実行する。**\n\n'
                         '| ID | 区分 | 確認すること | 手順 | 期待結果 | 結果 | メモ |\n|---|---|---|---|---|---|---|\n'
                         '| S-01 | スモーク | 起動 | 起動する | 画面が出る | OK | |\n'
                         '| T-01 | 本体 | 保存 | 保存する | 保存される | %s | %s |\n'
                         '| T-02 | 本体 | 読込 | 開く | 開ける | OK | |\n'
                         '| R-01 | 回帰 | 旧不具合 | 操作する | 落ちない | OK | |\n' % (t01, memo))

    def test_next_keeps_smoke_and_preamble(self):
        out = self.folder/'r2.md'
        r = self.sheet('next', self.round1(), '-o', out, '--round', '2')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        text = out.read_text(encoding='utf-8')
        self.assertIn('# 確認シート 第2回', text)
        self.assertNotIn('第1回', text)
        self.assertIn('返し方:', text)
        self.assertIn('スモーク（S-）を先に実行する', text)
        ids = [l.split('|')[1].strip() for l in text.splitlines() if l.startswith('| ') and '-0' in l]
        self.assertEqual(ids, ['S-01', 'T-01', 'R-01'])
        self.assertIn('| 前回: 落ちた |', text)
        out3 = self.folder/'r3.md'
        self.assertEqual(self.sheet('next', out, '-o', out3).returncode, 0)
        self.assertNotIn('前回: 前回:', out3.read_text(encoding='utf-8'))

    def test_next_on_finished_sheet_writes_nothing(self):
        out = self.folder/'r2.md'
        r = self.sheet('next', self.round1('OK', ''), '-o', out)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertFalse(out.exists())

    def test_csv_output_has_no_preamble(self):
        out = self.folder/'r2.csv'
        self.assertEqual(self.sheet('next', self.round1(), '-o', out).returncode, 0)
        self.assertTrue(out.read_text(encoding='utf-8-sig').startswith('ID,区分,'))
        self.assertEqual(self.sheet('summary', out).returncode, 1)


class NotionMarkdownTests(unittest.TestCase):
    def test_deep_heading_becomes_heading_3_and_nested_bold_is_flat(self):
        import md2blocks
        blocks = md2blocks.convert(['#### 小見出し\n', '- **a **b** c**\n', '##### さらに下\n'])
        self.assertEqual([b['type'] for b in blocks], ['heading_3', 'bulleted_list_item', 'heading_3'])
        self.assertEqual(blocks[0]['heading_3']['rich_text'][0]['text']['content'], '小見出し')
        rt = blocks[1]['bulleted_list_item']['rich_text']
        self.assertEqual([(r['text']['content'], r.get('annotations')) for r in rt], [('a b c', {'bold': True})])
        self.assertEqual(md2blocks.convert(['  #### 字下げ\n'])[0]['type'], 'paragraph')


class YoutubeSummaryTests(TemporaryCase):
    SCRIPT = ROOT/'skills/youtube-member-summary/scripts/normalize_summary.py'
    ANSWERS = {
        'A': '\ufeff選択されたソース**「t」**の内容に基づき、ご指定の構成で日本語要約を作成しました。\n---\n'
             '### 1) 結論\n・円安は**続く** [1, 2]\n・介入は限定的\n### 2) トピック別の要点\n#### 金利差\n説明です [3]。\n'
             '### 3) 専門用語・前提知識の補足\n**中学生向け説明**：金利とは値段です。\n\n\U0001F4A1 さらに深掘りしてみますか？\n',
        'B': '1) **結論**\n* 本文1\n2) **トピック別の要点**\n### **X**\n説明\n3) **専門用語・前提知識の補足**\n説明\n',
        'C': '**1) 結論**\n一文目。二文目は**大事**。\n**2) トピック別の要点**\n### **X**\n説明\n**3) 専門用語・前提知識の補足**\n説明\n',
        'D': '### 1. 結論\n1. **本文一**\n2. **本文二**\n### 2. トピック別の要点\n#### X\n説明\n### 3. 専門用語・前提知識の補足\n説明\n',
    }

    def run_script(self, *args):
        return subprocess.run([sys.executable, str(self.SCRIPT), *map(str, args)], capture_output=True, text=True,
                              encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8'))

    def normalize(self, answer_path, out):
        return self.run_script('normalize', '--answer', answer_path, '--url', 'https://youtu.be/x',
                               '--notebook', 'NB', '--out', out)

    def test_every_heading_variant_passes_both_checks(self):
        import md2blocks
        for name, text in self.ANSWERS.items():
            with self.subTest(variant=name):
                src = self.file(name + '.json', json.dumps({'answer': text}, ensure_ascii=False))
                out = self.folder/(name + '.md')
                r = self.normalize(src, out)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                md = out.read_text(encoding='utf-8')
                self.assertTrue(md.startswith('> https://youtu.be/x'))
                self.assertIn('## 結論\n\n- **', md)
                for gone in ('[1, 2]', '作成しました', '深掘り', '向け説明', '\ufeff'):
                    self.assertNotIn(gone, md)
                blocks = self.folder/(name + '.blocks.json')
                blocks.write_text(json.dumps(md2blocks.convert(md.splitlines(True)), ensure_ascii=False), encoding='utf-8')
                c = self.run_script('check', '--blocks', blocks)
                self.assertEqual(c.returncode, 0, c.stdout)

    def test_paragraph_conclusion_is_split_into_bold_items(self):
        out = self.folder/'c.md'
        self.assertEqual(self.normalize(self.file('c.txt', self.ANSWERS['C']), out).returncode, 0)
        self.assertIn('- **一文目。**\n- **二文目は大事。**', out.read_text(encoding='utf-8'))

    def test_unknown_layout_and_broken_blocks_fail(self):
        r = self.normalize(self.file('x.txt', '結論\n本文だけ\n'), self.folder/'x.md')
        self.assertEqual(r.returncode, 1)
        self.assertIn('大見出し', r.stdout)
        bad = self.file('bad.json', json.dumps([
            {'type': 'heading_2', 'heading_2': {'rich_text': [{'text': {'content': '結論'}}]}},
            {'type': 'paragraph', 'paragraph': {'rich_text': [{'text': {'content': '#### 見出し'}}]}}]))
        c = self.run_script('check', '--blocks', bad)
        self.assertEqual(c.returncode, 1)
        self.assertIn('####', c.stdout)
        self.assertEqual(self.normalize(self.file('n.json', '{"text": "x"}'), self.folder/'n.md').returncode, 2)


class ValidatorTests(TemporaryCase):
    def test_bundle_directory_reference_covers_its_files_only_under_assets(self):
        self.file('s/SKILL.md', '---\nname: s\ndescription: 雛形をコピーする。「作って」で使う。\n---\n'
                  '`assets/game/` をコピーする。\n')
        self.file('s/assets/game/src/main.ts', 'x')
        self.file('s/assets/other.txt', 'x')
        self.file('s/references/note.md', 'x')
        r = subprocess.run([sys.executable, str(ROOT/'skills/workflow-skill-architect/scripts/validate_skill.py'),
                            str(self.folder/'s')], capture_output=True, text=True, encoding='utf-8',
                           env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        self.assertNotIn('assets/game/src/main.ts', r.stdout)
        self.assertIn('assets/other.txt', r.stdout)
        self.assertIn('references/note.md', r.stdout)


@unittest.skipUnless(HAS_OPENPYXL, 'openpyxl が無い')
class StaticTriageTests(TemporaryCase):
    """申請書の読み出し → クラスタ化 → 判定 → 検査 → 書き戻しを通しで回す。"""
    SCRIPTS = ROOT/'skills/static-analysis-triage/scripts'
    HEADER = ['No.', 'ルールID', 'ファイル名', '指摘内容', '行番号', '該当コード', '判定', '分類コード', '根拠', '代替措置']
    ROWS = [
        [1, 'A5-1-1', 'src/motor.cpp', "Literal '100' used", 10, 'x = 100;'],
        [2, 'A5-1-1', 'src/motor.cpp', "Literal '200' used", 20, 'y = 200;'],
        [3, 'A5-1-1', 'src/vendor/lib.cpp', "Literal '300' used", 30, 'z = 300;'],
        [4, 'M0-1-9', 'src/io.cpp', 'Dead code', 40, 'return;'],
    ]

    def setUp(self):
        super().setUp()
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = '指摘一覧'
        ws['A1'] = '誤検知・逸脱申請書'
        for c, h in enumerate(self.HEADER, 1):
            ws.cell(row=3, column=c, value=h)
        for r, row in enumerate(self.ROWS, 4):
            for c, v in enumerate(row, 1):
                ws.cell(row=r, column=c, value=v)
        wb.create_sheet('表紙')['B2'] = '提出用'
        self.book = self.folder/'申請書.xlsx'
        wb.save(self.book)
        self.spec = {
            'source': {'workbook': str(self.book), 'sheet': '指摘一覧', 'header_row': 3, 'id_column': 'No.',
                       'columns': {'rule_id': 'ルールID', 'file': 'ファイル名', 'message': '指摘内容', 'line': '行番号',
                                   'tool': None, 'severity': None, 'function': None, 'code': '該当コード'}},
            'application_form': {'columns': {'verdict': '判定', 'code': '分類コード', 'rationale': '根拠',
                                             'alternative': '代替措置'},
                                 'verdict_labels': {'fix': '修正', 'deviate': '逸脱', 'false_positive': '誤検知',
                                                    'deferred': '保留'}},
            'deviation_record': {'template': None, 'sheet': '逸脱記録', 'header_row': 1, 'start_row': 2,
                                 'columns': {'seq': 'No.', 'rule_id': '逸脱ルール', 'file': '対象ファイル', 'line': '行番号',
                                             'code': '逸脱理由区分', 'rationale': '逸脱理由', 'alternative': '代替措置',
                                             'message': '指摘内容'}}}
        self.scope = {'tools': [{'name': 'Helix QAC', 'version': '2024.2'}], 'external_paths': ['src/vendor/'],
                      'decisions_db': str(self.folder/'db/decisions.json')}
        self.spec_path = self.file('work/form-spec.json', json.dumps(self.spec, ensure_ascii=False))
        self.scope_path = self.file('work/triage-scope.json', json.dumps(self.scope, ensure_ascii=False))

    def run_script(self, name, *args):
        return subprocess.run([sys.executable, str(self.SCRIPTS/name), *map(str, args)], capture_output=True,
                              text=True, encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8'))

    def clusters(self):
        findings = self.folder/'work/findings.json'
        r = self.run_script('read_findings.py', '--form-spec', self.spec_path, '-o', findings)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = self.folder/'work/clusters.json'
        r = self.run_script('cluster_findings.py', '--findings', findings, '--scope', self.scope_path, '-o', out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return out, json.loads(out.read_text(encoding='utf-8'))

    def judge(self, data):
        for c in data['clusters']:
            c['uniformity'] = 'uniform'
            c['status'] = 'done'
            if c['external']:
                c.update(verdict='deviate', code='DV-EXT', rationale='外部提供コードで変更できないため逸脱とする',
                         alternative='提供元に報告し、結合試験で該当箇所の動作を確認する')
            else:
                c.update(verdict='fix', code=None, rationale='名前付き定数に置き換えて修正する', alternative=None)

    def test_whole_flow_writes_copy_and_deviation_record(self):
        out, data = self.clusters()
        sizes = sorted(c['member_count'] for c in data['clusters'])
        self.assertEqual(sizes, [1, 1, 2])  # 数値だけ違う2件は束ねられ、外部コードは別クラスタ
        self.assertEqual(self.run_script('check_triage.py', out).returncode, 1)  # 未判定のまま
        self.judge(data)
        out.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        r = self.run_script('check_triage.py', out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        before = self.book.read_bytes()
        r = self.run_script('write_forms.py', '--clusters', out, '--form-spec', self.spec_path,
                            '--out-dir', self.folder/'out')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.book.read_bytes(), before)  # 原本は書き換えない
        import openpyxl
        ws = openpyxl.load_workbook(self.folder/'out'/self.book.name)['指摘一覧']
        self.assertEqual([ws.cell(row=r, column=7).value for r in range(4, 8)], ['修正', '修正', '逸脱', '修正'])
        self.assertEqual(ws.cell(row=6, column=8).value, 'DV-EXT')
        self.assertEqual(ws.cell(row=4, column=4).value, "Literal '100' used")
        records = [p for p in (self.folder/'out').iterdir() if p.name != self.book.name]
        self.assertEqual(len(records), 1, [p.name for p in records])
        rec = openpyxl.load_workbook(records[0]).active
        rows = [[c.value for c in row] for row in rec.iter_rows(min_row=2) if any(c.value for c in row)]
        self.assertEqual(len(rows), 1)
        self.assertIn('src/vendor/lib.cpp', rows[0])

    def test_writing_into_finding_column_stops_without_output(self):
        out, data = self.clusters()
        self.judge(data)
        out.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        self.spec['application_form']['columns']['rationale'] = '指摘内容'
        spec = self.file('work/bad-spec.json', json.dumps(self.spec, ensure_ascii=False))
        r = self.run_script('write_forms.py', '--clusters', out, '--form-spec', spec, '--out-dir', self.folder/'out')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('重なっている', r.stderr)
        self.assertFalse((self.folder/'out'/self.book.name).exists())

    def test_deviate_without_alternative_fails_check(self):
        out, data = self.clusters()
        self.judge(data)
        for c in data['clusters']:
            if c['external']:
                c['alternative'] = ''
        out.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        r = self.run_script('check_triage.py', out)
        self.assertEqual(r.returncode, 1)
        self.assertIn('代替措置', r.stdout + r.stderr)

    def test_saved_decision_is_reapplied_next_time(self):
        out, data = self.clusters()
        self.judge(data)
        out.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        r = self.run_script('cluster_findings.py', '--clusters', out, '--scope', self.scope_path, '--save-decisions')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        _, again = self.clusters()
        self.assertTrue(all(c['auto_applied'] for c in again['clusters'] if c['uniformity'] != 'individual'))


class NotionMdTests(TemporaryCase):
    """notion_md.py: 節への追記・タイトルでの探す/作る・選択肢の検査（API はモック）。"""
    SCHEMA = {'名前': {'type': 'title'}, '種別': {'type': 'select', 'select': {'options': [{'name': '日記'}, {'name': 'リサーチ'}]}},
              '日付': {'type': 'date'}, '要約': {'type': 'rich_text'}}
    PAGE = '# x\n\n## 体調\n- 睡眠:\n- 調子:\n\n## 今日の学び\n-\n\n## 雑記\n'

    def fake(self, hits=()):
        calls = []
        def request(method, path, payload=None):
            calls.append((method, path, payload))
            if path.startswith('/v1/data_sources/') and method == 'GET':
                return {'properties': self.SCHEMA}
            if path.endswith('/query'):
                return {'results': list(hits)}
            if method == 'POST' and path == '/v1/pages':
                return {'id': 'new-id', 'url': 'https://notion.so/new'}
            if method == 'GET' and '/markdown' in path:
                return {'markdown': self.PAGE, 'truncated': False, 'unknown_block_ids': []}
            if method == 'PATCH':
                return {'markdown': 'whole page'}
            raise AssertionError(path)
        return request, calls

    def run_md(self, argv, request):
        out = io.StringIO()
        with patch.object(notion_md, 'request', side_effect=request), patch.object(sys, 'argv', ['notion_md.py', *argv]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            try:
                notion_md.main()
                code = 0
            except SystemExit as e:
                code = e.code
        return code, out.getvalue()

    def test_append_fills_blank_skips_duplicate_and_adds_missing_section(self):
        request, calls = self.fake()
        code, out = self.run_md(['append', '--page-id', 'p1', '--section', '体調', '--line', '- 睡眠:6時間',
                                 '--section', '今日の学び', '--line', '- a', '--section', '読書', '--line', '- 本'], request)
        self.assertEqual(code, 0, out)
        self.assertIn('FILL(空欄を置換)', out)
        self.assertIn('FILL(空の箇条書きを置換)', out)
        patches = [c[2] for c in calls if c[0] == 'PATCH']
        upd = patches[0]['update_content']['content_updates']
        self.assertEqual(upd[0], {'old_str': '## 体調\n- 睡眠:\n- 調子:', 'new_str': '## 体調\n- 睡眠:6時間\n- 調子:'})
        self.assertEqual(upd[1], {'old_str': '## 今日の学び\n-', 'new_str': '## 今日の学び\n- a'})
        self.assertEqual(patches[1]['insert_content']['content'], '## 読書\n- 本')
        self.assertTrue(all(p['markdown_version'] == 'v2' for p in patches))
        self.assertNotIn('whole page', out)

    def test_empty_html_bullet_from_notion_is_filled_as_bullet(self):
        # Notion は雛形の空の `-` を <ul><li></li></ul> で返す。そこを箇条書きの1行で置き換える
        self.PAGE = '## トレード\n\n<ul>\n<li></li>\n</ul>\n\n## 雑記\n\n<ul>\n<li></li>\n</ul>\n'
        request, calls = self.fake()
        code, out = self.run_md(['append', '--page-id', 'p1', '--section', '雑記', '--line', 'テスト',
                                 '--line', '- 2行目'], request)
        self.assertEqual(code, 0, out)
        self.assertIn('FILL(空の箇条書きを置換)', out)
        upd = [c[2] for c in calls if c[0] == 'PATCH'][0]['update_content']['content_updates']
        self.assertEqual(upd, [{'old_str': '## 雑記\n\n<ul>\n<li></li>\n</ul>', 'new_str': '## 雑記\n\n- テスト\n- 2行目'}])

    def test_all_skip_sends_no_patch(self):
        self.PAGE = '## 雑記\n- 既にある\n'
        request, calls = self.fake()
        code, out = self.run_md(['append', '--page-id', 'p1', '--section', '雑記', '--line', '- 既にある'], request)
        self.assertEqual(code, 0)
        self.assertIn('SKIP', out)
        self.assertFalse([c for c in calls if c[0] == 'PATCH'])

    def test_daily_append_creates_from_template_when_missing(self):
        tpl = self.file('daily.md', '<callout icon="📅">{{date}}</callout>\n\n## 体調\n- 睡眠:\n')
        request, calls = self.fake()
        code, out = self.run_md(['append', '--data-source-id', 'ds', '--title', '2026-12-05', '--template', str(tpl),
                                 '--date', '2026-12-05', '--where', '種別=日記', '--set', '種別=日記', '--set', '日付=2026-12-05', '--icon', '📅',
                                 '--section', '体調', '--line', '- 睡眠:7時間'], request)
        self.assertEqual(code, 0, out)
        self.assertIn('CREATE', out)
        post = [c[2] for c in calls if c[0] == 'POST' and c[1] == '/v1/pages'][0]
        self.assertIn('2026-12-05</callout>', post['markdown'])
        self.assertEqual(post['properties']['種別'], {'select': {'name': '日記'}})
        self.assertEqual(post['parent'], {'type': 'data_source_id', 'data_source_id': 'ds'})
        q = [c[2] for c in calls if c[1].endswith('/query')][0]
        self.assertIn({'property': '名前', 'title': {'equals': '2026-12-05'}}, q['filter']['and'])
        self.assertNotIn({'property': '日付', 'date': {'equals': '2026-12-05'}}, q['filter']['and'])

    def test_old_str_is_unique_even_with_prefix_heading_and_repeated_section(self):
        self.PAGE = '## 雑記\n\n## 雑記帳\n- y\n'
        request, calls = self.fake()
        code, out = self.run_md(['append', '--page-id', 'p1', '--section', '雑記', '--line', '- a',
                                 '--section', '雑記', '--line', '- b'], request)
        self.assertEqual(code, 0, out)
        upd = [c[2] for c in calls if c[0] == 'PATCH'][0]['update_content']['content_updates']
        self.assertEqual(len(upd), 1)
        self.assertEqual(self.PAGE.count(upd[0]['old_str']), 1)
        self.assertEqual(upd[0]['new_str'], '## 雑記\n- a\n- b\n\n## 雑記帳')

    def test_fullwidth_colon_blank_is_filled_and_env_data_source(self):
        self.PAGE = '## 体調\n- 睡眠：\n'
        request, calls = self.fake()
        with patch.dict(os.environ, {'BRAIN_DS': 'ds-from-env'}):
            code, out = self.run_md(['append', '--data-source-id', 'env:BRAIN_DS', '--title', 'd', '--where', '種別=日記',
                                     '--section', '体調', '--line', '- 睡眠:6時間'], request)
        self.assertEqual(code, 0, out)
        self.assertIn('FILL', out)
        self.assertTrue(any(c[1] == '/v1/data_sources/ds-from-env/query' for c in calls))
        with patch.dict(os.environ, {}, clear=True):
            code, _ = self.run_md(['search', '--data-source-id', 'env:BRAIN_DS'], request)
        self.assertEqual(code, 2)

    def test_unknown_select_option_stops_before_writing(self):
        body = self.file('b.md', '本文')
        request, calls = self.fake()
        code, _ = self.run_md(['create', '--data-source-id', 'ds', '--title', 't', '--file', str(body), '--set', '種別=雑談'], request)
        self.assertEqual(code, 2)
        self.assertFalse([c for c in calls if c[0] in ('POST', 'PATCH') and not c[1].endswith('/query')])

    def test_search_prints_one_line_per_page(self):
        hit = {'id': 'abc', 'created_time': '2026-12-01T00:00:00Z', 'properties': {
            '名前': {'type': 'title', 'title': [{'plain_text': 'UDS 調査'}]}, '種別': {'type': 'select', 'select': {'name': 'リサーチ'}},
            '日付': {'type': 'date', 'date': {'start': '2026-12-02'}}, '要約': {'type': 'rich_text', 'rich_text': []}}}
        request, _ = self.fake([hit])
        code, out = self.run_md(['search', '--data-source-id', 'ds', '--query', 'UDS'], request)
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), '2026-12-02\tUDS 調査\tリサーチ\tabc')



class NotionGrepTests(TemporaryCase):
    """notion_grep.py: 差分同期（変わったページだけ読む・消えたページを消す）と抜粋検索（API はモック）。"""
    SCHEMA = NotionMdTests.SCHEMA
    A = '11111111-1111-1111-1111-111111111111'
    B = '22222222-2222-2222-2222-222222222222'

    def page(self, pid, title, edited, kind='リサーチ', date='2026-12-01'):
        return {'object': 'page', 'id': pid, 'created_time': '2026-11-01T00:00:00Z', 'last_edited_time': edited,
                'properties': {'名前': {'type': 'title', 'title': [{'plain_text': title}]},
                               '種別': {'type': 'select', 'select': {'name': kind}},
                               '日付': {'type': 'date', 'date': {'start': date}}}}

    def fake(self, pages, bodies):
        calls = []
        def request(method, path, payload=None):
            calls.append((method, path))
            if method == 'GET' and path.startswith('/v1/data_sources/'):
                return {'properties': self.SCHEMA}
            if path.endswith('/query'):
                return {'results': list(pages), 'has_more': False}
            if '/markdown' in path:
                pid = path.split('/')[3]
                return {'markdown': bodies[pid], 'truncated': False}
            raise AssertionError(path)
        return request, calls

    def run_grep(self, argv, request):
        out = io.StringIO()
        with patch.object(notion_md, 'request', side_effect=request), \
                patch.dict(os.environ, {'NOTION_GREP_CACHE': str(self.folder / 'cache')}), \
                patch.object(sys, 'argv', ['notion_grep.py', '--data-source-id', 'abcd' + '0' * 28, *argv]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            try:
                notion_grep.main()
                code = 0
            except SystemExit as e:
                code = e.code
        return code, out.getvalue()

    def reads(self, calls):
        return [c[1] for c in calls if '/markdown' in c[1]]

    def test_search_returns_snippets_only_and_ranks_by_count(self):
        long_body = 'あ' * 300 + ' hooks は PreToolUse で止められる。' + 'い' * 300 + '\n\n<callout>Hooks の要約</callout>\n'
        bodies = {self.A: long_body, self.B: '本文に hooks が1回だけ\n'}
        request, _ = self.fake([self.page(self.A, '調査A', '2026-12-01T00:00:00.000Z'),
                                self.page(self.B, '調査B', '2026-12-01T00:00:00.000Z', date='2026-12-03')], bodies)
        code, out = self.run_grep(['ＨＯＯＫＳ'], request)
        self.assertEqual(code, 0, out)
        lines = out.splitlines()
        self.assertTrue(lines[0].startswith('2026-12-01\t調査A\tリサーチ\t' + self.A + '\t2件'), out)
        self.assertIn('  …', lines[1])
        self.assertNotIn('<callout>', out)
        self.assertLess(len(out), 400)  # 600字の本文を丸ごと返さない
        self.assertTrue(lines[3].startswith('2026-12-03\t調査B\t'), out)

    def test_and_terms_where_and_no_hit(self):
        bodies = {self.A: 'UDS と DTC の話\n', self.B: 'UDS だけ\n'}
        request, _ = self.fake([self.page(self.A, 'a', '2026-12-01T00:00:00.000Z'),
                                self.page(self.B, 'b', '2026-12-01T00:00:00.000Z', kind='日記')], bodies)
        code, out = self.run_grep(['uds', 'dtc'], request)
        self.assertEqual((code, out.count('\t')), (0, 4), out)
        code, out = self.run_grep(['uds', '--where', '種別=日記', '--no-sync'], request)
        self.assertIn('\tb\t', out)
        self.assertNotIn('\ta\t', out)
        code, out = self.run_grep(['存在しない語', '--no-sync'], request)
        self.assertEqual(out.strip(), '該当なし')

    def test_markdown_escapes_are_removed_for_match_and_snippet(self):
        bodies = {self.A: '\\[\\[2026-09-01\\_AgentSkills定番\\]\\] を参照\n'}
        request, _ = self.fake([self.page(self.A, 'a', '2026-12-01T00:00:00.000Z')], bodies)
        code, out = self.run_grep(['09-01_agentskills'], request)
        self.assertEqual(code, 0, out)
        self.assertIn('  [[2026-09-01_AgentSkills定番]] を参照', out)

    def test_incremental_sync_reads_only_changed_and_drops_removed(self):
        old = '2026-11-01T00:00:00.000Z'
        bodies = {self.A: '古い本文\n', self.B: 'B の本文\n'}
        request, calls = self.fake([self.page(self.A, 'a', old), self.page(self.B, 'b', old)], bodies)
        self.assertEqual(self.run_grep(['--sync-only'], request)[0], 0)
        self.assertEqual(len(self.reads(calls)), 2)
        # 変更なし → 読み直さない
        request, calls = self.fake([self.page(self.A, 'a', old), self.page(self.B, 'b', old)], bodies)
        self.run_grep(['--sync-only'], request)
        self.assertEqual(self.reads(calls), [])
        # A だけ更新、B は削除
        bodies = {self.A: '新しい本文\n'}
        request, calls = self.fake([self.page(self.A, 'a', '2026-12-05T00:00:00.000Z')], bodies)
        code, out = self.run_grep(['新しい'], request)
        self.assertEqual(len(self.reads(calls)), 1)
        self.assertIn(self.A, out)
        self.assertFalse(list((self.folder / 'cache').rglob(self.B + '.md')))

    def test_page_edited_near_last_sync_is_reread(self):
        now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:00.000Z')
        bodies = {self.A: '1回目\n'}
        request, calls = self.fake([self.page(self.A, 'a', now)], bodies)
        self.run_grep(['--sync-only'], request)
        bodies[self.A] = '同じ分の2回目\n'
        request, calls = self.fake([self.page(self.A, 'a', now)], bodies)
        code, out = self.run_grep(['2回目'], request)
        self.assertIn(self.A, out)

    def test_missing_env_or_cache_stops_with_2_without_creating_cache(self):
        request, calls = self.fake([], {})
        with patch.dict(os.environ, {}, clear=True):
            out = io.StringIO()
            with patch.object(notion_md, 'request', side_effect=request), \
                    patch.dict(os.environ, {'NOTION_GREP_CACHE': str(self.folder / 'cache')}), \
                    patch.object(sys, 'argv', ['notion_grep.py', '--data-source-id', 'env:NOTION_BRAIN_DS', 'x']), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as cm:
                    notion_grep.main()
        self.assertEqual(cm.exception.code, 2)
        self.assertFalse((self.folder / 'cache').exists())
        self.assertEqual(calls, [])
        self.assertEqual(self.run_grep(['x', '--no-sync'], request)[0], 2)

class RevealFileTests(TemporaryCase):
    def test_dry_run_selects_first_of_same_folder_and_missing_path_fails(self):
        reveal = load('reveal', 'reveal-file/scripts/reveal.py')
        a = self.file('a.pdf', 'x')
        b = self.file('b.pdf', 'x')
        with patch.object(reveal.platform, 'system', return_value='Darwin'), \
                patch.object(reveal, 'is_wsl', return_value=False), \
                patch.object(reveal, 'is_remote_shell', return_value=False):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(reveal.main(['--dry-run', str(a), str(b)]), 0)
            self.assertIn('SAME-FOLDER', out.getvalue())
            self.assertIn('-R', out.getvalue())
            self.assertIn('a.pdf', out.getvalue())
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(reveal.main(['--dry-run', str(self.folder/'none.pdf')]), 1)


class CppScriptTests(TemporaryCase):
    def run_script(self, rel, *args):
        return subprocess.run([sys.executable, str(ROOT/'skills'/rel), *map(str, args)], capture_output=True,
                              text=True, encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8'))

    def test_scan_finds_code_but_not_comments_or_strings(self):
        self.file('src/a.cpp', '#include <cstdlib>\nint f(int a) {\n  int* p = (int*)malloc(4);\n  goto end;\nend:\n  return a;\n}\n')
        self.file('src/b.cpp', '// malloc(4) goto end;\nconst char* s = "goto end; malloc(1)";\n/* (int*)x */\n')
        out = self.folder/'scan.json'
        r = self.run_script('cpp14-code-review/scripts/scan_cpp_rules.py', self.folder/'src', '-o', out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        found = {(Path(x['file']).name, x['rule'], x['line']) for x in json.loads(out.read_text(encoding='utf-8'))['findings']}
        for hit in [('a.cpp', 'BAN-003', 3), ('a.cpp', 'CAST-001', 3), ('a.cpp', 'CTRL-001', 4)]:
            self.assertIn(hit, found)
        self.assertFalse({f for f in found if f[0] == 'b.cpp' and f[1] in ('BAN-003', 'CAST-001', 'CTRL-001')})
        self.assertEqual(self.run_script('cpp14-code-review/scripts/scan_cpp_rules.py', self.folder/'none',
                                         '-o', out).returncode, 1)

    def test_doxygen_requires_sideeffect_and_matching_params(self):
        good = ('/**\n * @brief 加算\n * @param[in] a 左\n * @param[in] b 右\n * @return 和\n * @sideeffect なし\n */\n'
                'int add(int a, int b);\n')
        self.file('ok.h', '#pragma once\n' + good)
        self.file('ng.h', '#pragma once\n' + good + '\n/**\n * @brief 初期化\n * @param[in] x 値\n */\nvoid init(int y);\n')
        script = 'nextdesign-cpp14-implementation/scripts/validate_doxygen.py'
        self.assertEqual(self.run_script(script, self.folder/'ok.h').returncode, 0)
        r = self.run_script(script, self.folder/'ng.h')
        self.assertEqual(r.returncode, 1)
        self.assertIn('@sideeffect', r.stdout)
        self.assertIn('引数 y', r.stdout)


class RuleIndexTests(TemporaryCase):
    SCRIPT = ROOT/'skills/cpp14-rule-reference/scripts/rule_index.py'

    def run_script(self, *args):
        return subprocess.run([sys.executable, str(self.SCRIPT), *map(str, args)], capture_output=True, text=True,
                              encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8'))

    def test_build_marks_definitions_and_find_lists_them_first(self):
        local = self.folder/'local'
        self.file('local/autosar/g.txt', 'See A7-1-2 below.\nRule A7-1-2 (required, implementation)\n本文\n')
        self.file('local/cert/c.md', 'EXP34-CPP. Do not dereference null pointers\n')
        self.assertEqual(self.run_script('find', 'A7-1-2', '--local', local).returncode, 2)  # 索引がまだ無い
        r = self.run_script('build', '--local', local)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.run_script('find', 'a7-1-2', 'EXP34-CPP', '--local', local)
        self.assertEqual(r.returncode, 0, r.stdout)
        lines = r.stdout.splitlines()
        self.assertIn('定義(required)', lines[0])
        self.assertIn('l.2', lines[0])
        self.assertIn('言及', lines[1])
        self.assertIn('CERT C++', lines[2])
        r = self.run_script('find', 'M0-1-9', '--local', local)
        self.assertEqual(r.returncode, 1)
        self.assertIn('NOTFOUND', r.stdout)

    def test_empty_local_and_missing_local(self):
        (self.folder/'local/autosar').mkdir(parents=True)
        self.assertEqual(self.run_script('build', '--local', self.folder/'local').returncode, 1)
        self.assertEqual(self.run_script('build', '--local', self.folder/'none').returncode, 2)


class MermaidCheckTests(TemporaryCase):
    """描画はせず、render_mermaid.cjs が返す形の座標を手で作って判定だけを確かめる"""

    def box(self, label, x, y, w=80, h=40):
        return {'label': label, 'box': [x, y, w, h]}

    def line(self, *points, eid=None):
        pts = []
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            n = max(1, int(max(abs(x1 - x0), abs(y1 - y0)) // 3))
            pts += [[x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n] for k in range(n)]
        pts.append(list(points[-1]))
        return {'id': eid, 'points': pts}

    def codes(self, **geometry):
        r = {'nodes': [], 'clusters': [], 'edges': [], 'labels': [], 'clips': []}
        r.update(geometry)
        return [(sev, code) for sev, code, _ in mermaid_check.check(r)]

    def test_palette_colors_pass_and_others_warn(self):
        ok = ('flowchart LR\n    classDef ai fill:#E8EEF5,stroke:#3A6A9E,color:#262626\n'
              '    classDef now fill:#1f5a8c,stroke:#174A75,color:#fff\n    linkStyle 0 stroke:none')
        self.assertEqual(mermaid_check.check_style(ok, {}), [])
        bad = 'flowchart LR\n    classDef x fill:#ff0000,stroke:red\n    style A fill:#E8EEF5\n    A[fill:#123456 はラベル]'
        found = mermaid_check.check_style(bad, {})
        self.assertEqual([(s, c) for s, c, _ in found], [('WARN', 'COLOR')])
        self.assertIn('#ff0000', found[0][2])
        self.assertNotIn('#123456', found[0][2])

    def test_long_labels_counted_in_full_width_units(self):
        r = {'nodes': [{'label': 'あ' * 31}, {'label': 'validate_manifest_and_build.py'}],
             'labels': [{'label': 'い' * 15}, {'label': 'manifest.json'}]}
        found = [(s, c, m) for s, c, m in mermaid_check.check_style('flowchart LR', r)]
        self.assertEqual([c for _, c, _ in found], ['LONGLABEL', 'LONGLABEL'])
        self.assertTrue(all(s == 'WARN' for s, _, _ in found))

    def test_clean_chain_has_no_findings(self):
        nodes = [self.box('A', 0, 0), self.box('B', 0, 100)]
        self.assertEqual(self.codes(nodes=nodes, edges=[self.line((40, 40), (40, 100))]), [])

    def test_line_through_unrelated_box(self):
        nodes = [self.box('A', 0, 0), self.box('B', 0, 100), self.box('C', 0, 200)]
        self.assertIn(('ERROR', 'THROUGH'), self.codes(nodes=nodes, edges=[self.line((40, 40), (40, 200))]))

    def test_corner_graze_is_warning_only(self):
        nodes = [self.box('A', 0, 0), self.box('B', 200, 0), self.box('C', 100, 36)]
        found = self.codes(nodes=nodes, edges=[self.line((80, 20), (100, 40), (104, 40), (200, 20))])
        self.assertIn(('WARN', 'GRAZE'), found)
        self.assertNotIn(('ERROR', 'THROUGH'), found)

    def test_line_across_unrelated_cluster_and_title(self):
        nodes = [self.box('A', 0, 0), self.box('B', 0, 300), self.box('M', 200, 150)]
        clusters = [{'label': 'G', 'box': [-20, 100, 200, 150], 'title': [0, 100, 80, 20]}]
        found = self.codes(nodes=nodes, clusters=clusters, edges=[self.line((40, 40), (40, 300))])
        self.assertIn(('ERROR', 'CLUSTER'), found)
        self.assertIn(('ERROR', 'TITLE'), found)

    def test_line_into_own_cluster_is_allowed(self):
        nodes = [self.box('A', 0, 0), self.box('B', 0, 150)]
        clusters = [{'label': 'G', 'box': [-20, 120, 120, 100], 'title': None}]
        self.assertEqual(self.codes(nodes=nodes, clusters=clusters, edges=[self.line((40, 40), (40, 150))]), [])

    def test_overlapping_boxes(self):
        nodes = [self.box('A', 0, 0), self.box('B', 50, 20)]
        self.assertIn(('ERROR', 'OVERLAP'), self.codes(nodes=nodes))

    def test_label_on_other_line(self):
        nodes = [self.box('A', 0, 0), self.box('B', 0, 200), self.box('C', 200, 0), self.box('D', 200, 200)]
        edges = [self.line((40, 40), (40, 200), eid='ab'), self.line((240, 40), (240, 200), eid='cd')]
        labels = [{'edge': 'ab', 'label': 'x', 'box': [20, 100, 240, 20]}]
        self.assertIn(('ERROR', 'LABEL'), self.codes(nodes=nodes, edges=edges, labels=labels))

    def test_lines_on_top_of_each_other(self):
        nodes = [self.box('A', 0, 0), self.box('B', 0, 300), self.box('C', 100, 0), self.box('D', 100, 300)]
        edges = [self.line((40, 40), (90, 60), (90, 280), (40, 300)),
                 self.line((140, 40), (91, 60), (91, 280), (140, 300))]
        self.assertIn(('ERROR', 'SAMELINE'), self.codes(nodes=nodes, edges=edges))

    def test_crossing_and_detour_are_warnings(self):
        nodes = [self.box('A', 0, 0), self.box('B', 200, 200), self.box('C', 200, 0), self.box('D', 0, 200)]
        edges = [self.line((80, 40), (200, 200)), self.line((200, 40), (80, 200)),
                 self.line((0, 20), (-100, 20), (-100, 600), (600, 600), (600, 20), (280, 20))]
        found = self.codes(nodes=nodes, edges=edges)
        self.assertIn(('WARN', 'CROSS'), found)
        self.assertIn(('WARN', 'DETOUR'), found)
        self.assertFalse([c for c in found if c[0] == 'ERROR'])

    def test_parse_error_keeps_line_and_token(self):
        msg = "Parse error on line 2:\n...A[x\n----^\nExpecting 'SQE', 'PE', got 'EOF'"
        self.assertEqual(mermaid_check.check({'parseError': msg}),
                         [('ERROR', 'PARSE', "Parse error on line 2: got 'EOF'")])

    def test_clip_render_is_error_and_font_is_warning(self):
        clips = [{'phase': 'render', 'label': 'a', 'need': [10, 5], 'have': [8, 5]},
                 {'phase': 'font', 'label': 'b', 'need': [10, 5], 'have': [8, 5]}]
        self.assertEqual(self.codes(clips=clips), [('ERROR', 'CLIP'), ('WARN', 'CLIPFONT')])

    def test_extract_reports_first_source_line(self):
        md = self.folder/'doc.md'
        md.write_text("# t\n\n```mermaid\nflowchart TB\n  A-->B\n```\n\n~~~mermaid\ngraph LR\n~~~\n", encoding='utf-8')
        self.assertEqual(mermaid_check.extract(str(md)),
                         [(4, 'flowchart TB\n  A-->B'), (9, 'graph LR')])

    def run_main(self, *extra, renders=(), install_result=None):
        md = self.folder/'doc.md'
        md.write_text("```mermaid\nflowchart TB\n  A-->B\n```\n", encoding='utf-8')
        calls, out = [], io.StringIO()
        queue = list(renders)
        ok = {'results': [{'id': '01-doc-2', 'nodes': [], 'clusters': [], 'edges': [], 'labels': [], 'clips': []}]}

        def fake_render(*args):
            calls.append('render')
            return queue.pop(0) if queue else ok

        def fake_install(*args):
            calls.append(('install', args[-1]))
            return install_result

        with patch.object(sys, 'argv', ['check_mermaid.py', str(md), '--deps', str(self.folder/'deps'), *extra]), \
                patch.object(mermaid_check.shutil, 'which', return_value='/usr/bin/node'), \
                patch.object(mermaid_check, 'render', fake_render), \
                patch.object(mermaid_check, 'install_packages', fake_install), \
                patch.object(mermaid_check, 'install_browser', fake_install), contextlib.redirect_stdout(out):
            code = mermaid_check.main()
        return code, calls, out.getvalue()

    def test_missing_packages_are_installed_then_checked(self):
        code, calls, out = self.run_main(renders=[{'error': 'deps', 'missing': ['mermaid']},
                                                  {'error': 'browser', 'cli': 'cli.js'}])
        self.assertEqual(code, 0)
        self.assertEqual(calls, ['render', ('install', ['mermaid']), 'render', ('install', 'cli.js'), 'render'])
        self.assertIn('問題なし', out)

    def test_failed_install_exits_2_with_reason(self):
        code, calls, out = self.run_main(renders=[{'error': 'browser', 'cli': 'cli.js'}], install_result='403 blocked')
        self.assertEqual(code, 2)
        self.assertIn('403 blocked', out)
        self.assertEqual(calls.count('render'), 1)

    def test_no_install_stops_without_installing(self):
        code, calls, out = self.run_main('--no-install', renders=[{'error': 'deps', 'missing': ['playwright']}])
        self.assertEqual(code, 2)
        self.assertEqual(calls, ['render'])

    def test_missing_node_exits_2(self):
        md = self.folder/'doc.md'
        md.write_text("```mermaid\nflowchart TB\n```\n", encoding='utf-8')
        out = io.StringIO()
        with patch.object(sys, 'argv', ['check_mermaid.py', str(md)]), \
                patch.object(mermaid_check.shutil, 'which', return_value=None), contextlib.redirect_stdout(out):
            self.assertEqual(mermaid_check.main(), 2)
        self.assertIn('Node.js', out.getvalue())


@unittest.skipUnless(HAS_PPTX, 'python-pptx が無い')
class SlideLayoutTests(TemporaryCase):
    """visual-pptx-slides: 文字と線・箱の重なりの検査と、読みにくい改行の自動の直し"""
    ENV = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1', SLIDE_SKILL_DIR=str(SLIDES))

    def run_py(self, *args):
        r = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, encoding='utf-8',
                           cwd=self.folder, env=self.ENV)
        self.assertNotIn('Traceback', r.stderr, r.stderr)
        return r

    def build(self, body, name='deck.pptx'):
        """1枚の本文だけを書いて、できた pptx のパスを返す"""
        self.file('one.py', 'import os, sys\nsys.path.insert(0, os.path.join(os.environ["SLIDE_SKILL_DIR"], "scripts"))\n'
                  'from navy_parts import *\nfrom diagram_core import *\nsetup(series="検査", tabs=None)\n'
                  'cover("検査", "見出し", "副題", chapters=[])\ns = frame("章", "主張の見出し", lead="説明")\nc = Canvas("navy")\n'
                  + body + f'\nc.to_pptx(s)\nfinish(os.path.abspath("{name}"))\n')
        r = self.run_py(self.folder/'one.py')
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.folder/name

    def codes(self, deck):
        out = deck.with_suffix('.json')
        self.run_py(SLIDES/'scripts/check_deck.py', deck, '--json', out)
        found = json.loads(out.read_text(encoding='utf-8'))['issues']
        return sorted({(f['level'], f['code'], f['slide']) for f in found if f['code'] != 'DENSE'})

    def test_text_crossed_by_lines_and_boxes_is_error(self):
        # 直す前は、この2枚のはみ出しと線の重なりを1件も指摘しなかった
        for f in ('build_deck.py', 'outline.md'):
            self.file(f, (SLIDES/'evals/files/fix-layout'/f).read_text(encoding='utf-8'))
        self.run_py(self.folder/'build_deck.py')
        self.assertEqual(self.codes(self.folder/'out/deck.pptx'),
                         [('ERROR', 'OVERFLOW', 3), ('ERROR', 'OVERFLOW', 4), ('ERROR', 'OVERLAP', 4)])

    def test_intended_line_can_be_named_out_of_the_check(self):
        text = 'c.text(3, 3, 4, 0.4, "取り消した項目", 16)\n'
        for name, found in (('L:strike', [('ERROR', 'OVERLAP', 2)]), ('X:strike', [])):
            deck = self.build(text + f'c.line(3, 3.2, 5, 3.2, color="warn", lw=2, name="{name}")')
            self.assertEqual(self.codes(deck), found, name)

    def test_symbol_outside_console_code_page_does_not_stop_the_check(self):
        # 指摘に引いた ✓ が cp932 で書けずに落ち、前の周の合格の記録が残っていた
        deck = self.build('c.text(3, 3, 4, 0.4, "✓ 確かめた項目", 16)\nc.line(3, 3.2, 5, 3.2, color="warn", lw=2)')
        out = self.file('check.json', '{"status": "ok", "errors": 0}')
        r = subprocess.run([sys.executable, str(SLIDES/'scripts/check_deck.py'), str(deck), '--json', str(out)],
                           capture_output=True, env=dict(self.ENV, PYTHONIOENCODING='cp932'))
        self.assertNotIn(b'Traceback', r.stderr)
        self.assertEqual(json.loads(out.read_text(encoding='utf-8'))['status'], 'error')

    def test_bundled_examples_and_template_have_no_findings(self):
        from concurrent.futures import ThreadPoolExecutor
        made = {SLIDES/f'assets/examples/navy_{n}_deck.py': f'out/{n}_deck.pptx' for n in ('diagram', 'genai', 'mechanism')}
        # 雛形は自分のあるフォルダに書き出すので、写してから走らせる
        template = self.file('build_deck.py', (SLIDES/'assets/templates/build_deck_navy.py').read_text(encoding='utf-8'))
        made[template] = 'out/deck.pptx'

        def one(item):
            self.run_py(item[0])
            return item[0].name, self.codes(self.folder/item[1])
        with ThreadPoolExecutor() as pool:
            for name, found in pool.map(one, made.items()):
                self.assertEqual(found, [], name)

    def test_only_unreadable_breaks_are_changed(self):
        sys.path.insert(0, str(SLIDES/'scripts'))
        self.addCleanup(sys.path.remove, str(SLIDES/'scripts'))
        import textmetrics as tm
        bad = '× 効いているか分からない'
        lines = tm.wrap_lines(bad, 14, 2.1, True)
        self.assertLessEqual(len(lines[-1]), 2)      # 直さなければ「ない」だけが次の行に落ちる
        fixed = tm.tidy(bad, 14, 2.1, True)
        self.assertEqual(fixed.replace('\v', ''), bad)
        self.assertEqual(fixed.count('\v') + 1, len(lines))
        for ok in ('大事な指示が埋もれる', '手で入れた\n改行', '[[強調]]が効いているか分からない'):
            self.assertEqual(tm.tidy(ok, 14, 2.1, True), ok)
        # 幅がちょうど同じだと PowerPoint は折り返す。計算も同じにしないと「C / R」を見逃す
        self.assertEqual(tm.wrap_lines('CR', 12, tm.text_w('CR', 12)), ['C', 'R'])

    def test_added_break_and_underscore_face_are_not_reported_as_hand_edits(self):
        from pptx import Presentation
        deck = self.build('c.rect(3, 3, 2.0, 0.8, fill="panel", line="primary", text="効いているか分からない\\nSpeed_Set", size=14)')
        prs = Presentation(str(deck))
        shape = next(x for x in prs.slides[1].shapes if x.has_text_frame and 'Speed_Set' in x.text_frame.text)
        self.assertIn('\v', shape.text_frame.text)
        faces = {r.font.name for p in shape.text_frame.paragraphs for r in p.runs if r.text == '_'}
        self.assertEqual(faces, {'Segoe UI'})
        for p in shape.text_frame.paragraphs:      # 前の版で作った pptx（自動の改行が無い）と比べても違いにしない
            for br in p._p.findall('{http://schemas.openxmlformats.org/drawingml/2006/main}br'):
                p._p.remove(br)
        old = self.folder/'old.pptx'
        prs.save(str(old))
        r = self.run_py(SLIDES/'scripts/diff_deck.py', deck, old)
        self.assertNotIn('TEXT', r.stdout)
        shape.text_frame.paragraphs[0].add_line_break()      # 手で入れた改行（Shift+Enter）は違いに出し、build_deck.py での書き方で見せる
        shape.text_frame.paragraphs[0].add_run().text = '追記'
        prs.save(str(old))
        r = self.run_py(SLIDES/'scripts/diff_deck.py', deck, old)
        self.assertIn(r'\v追記', r.stdout)

    def test_components_do_not_overlap_themselves(self):
        # 差し戻しの線が書類の札を、成果物の箱が最後の工程を、見出しが補足を、枠の札が条件を隠していた
        flow = """
def flow(who, loop, output=None):
    names = ["要求を\\n整理する", "自動で\\n検査", "設計書を\\n作る", "結果を\\n確認", "差分を\\nまとめる", "テストを\\n作る"]
    lane_flow(c, MX, BY, CW, BH, [(o, f"{i} {n}") for i, (o, n) in enumerate(zip(who, names), 1)],
              artifacts=[("承認済み", {"人": "h", "AI": "a", "機械": "m"}[o]) for o in who[:-1]], output=output, loop=loop)
"""
        cases = {
            '差し戻しが隣の札を貫く': 'flow(["人", "AI", "人", "機械", "人", "AI"], (3, 1, "NGならAIが直す"), "成果物\\n一式")',
            '隣り合う札が重なる': 'flow(["人", "機械", "人", "機械", "人"], (4, 3, "NGならAIが直す"), "完成")',
            '差し戻しが札の列を貫く': 'flow(["AI", "機械", "AI", "人"], (4, 1, "NG"), "完成")',
            '最後の工程が一番下の帯': 'flow(["人", "機械", "AI", "人", "機械"], (4, 2, "NG"), "成果物\\n一式")',
            'ガント6行': 's.gantt([(0, "4月"), (.5, "10月")], [{"label": "準備", "sub": "環境と手本", "bars": [(i * .1, i * .1 + .4, "環境づくり", "solid")]} for i in range(6)], now=.3, now_label="いま")',
            'マトリクス6行': 's.matrix(["速さ", "費用"], [{"label": f"{k}案", "sub": "自動生成", "cells": {0: "◎"}} for k in "ABCDEF"])',
            '棒グラフの基準線': 's.bar_ranking([("レビュー", 60), ("静的解析", 41), ("単体テスト", 40), ("結合テスト", 12)], highlight=0, highlight_text="ここを減らす", baseline=41, baseline_label="中央値 41分")',
            '3系列の値': 's.column_compare([(k, [10, 24, 96]) for k in ("設計", "実装", "テスト", "調査")], [("前", "tertiary"), ("後", "primary"), ("目標", "primary_soft")], fmt="{:g}件")',
            '枠の中の ref と入れ子': 'sequence(c, MX, 1.6, CW, 5.3, lifelines=["VehicleApp", "SpeedCtrl", "CanIf"], rows=[("call", 0, 1, "Init()"), ("call", 0, 1, "Get()"), ("ref", 0, 2, "送信リトライ（図 3-4）"), ("ref", 0, 2, "別の図"), ("self", 2, "カウンタを +1 する"), ("ret", 1, 0, "ack")], frags=[("alt", "初期化済み", 1, 4, [(2, "未初期化")]), ("opt", "result≠kOk", 2, 2)])',
        }
        body = flow
        for call in cases.values():
            body += ('c.to_pptx(s)\ns = frame("章", "次の図"); c = Canvas("navy")\n' if body != flow else '') + call + '\n'
        deck = self.build(body)
        names = dict(enumerate(cases, 2))
        self.assertEqual([(names[f[2]], *f[:2]) for f in self.codes(deck)], [])

    def test_text_leaving_the_box_or_the_place_under_it_is_error(self):
        deck = self.build('panel(s, MX, BY, 3.0, 1.2, "見出し", kind="white")\n'
                          's.text(MX + 0.2, BY + 0.5, 2.6, 0.6, "目的を1行で書く\\n守ることは3つまで\\n出力の名前を決める\\n確かめ方を書く", size=14)\n'
                          's = frame("章", "要点帯が2行", band="完了条件を測れる形で先に決めておけば、AIは自分で検査して直せるので、人は最後の判断だけに集中して時間を使える")\n'
                          's = frame("章", "箱の下に隠れる")\nc.text(3, 3, 2, 0.4, "隠れる文字", 14)\nc.rect(2.8, 2.9, 3, 0.8, fill="panel", line="primary")\n'
                          'c.to_pptx(s)\ns = frame("章", "丸の角は空いている")\nc = Canvas("navy")\nc.ellipse(4, 3.5, 2, 2, fill="ai_soft")\nc.text(4.8, 2.52, 2, 0.3, "丸の外の説明", 12)')
        self.assertEqual(self.codes(deck), [('ERROR', 'OVERFLOW', 2), ('ERROR', 'OVERFLOW', 3), ('ERROR', 'OVERLAP', 4)])

    def test_unusual_shapes_do_not_stop_the_check(self):
        from pptx import Presentation
        from pptx.util import Inches
        deck = self.build('c.text(3, 3, 4, 0.4, "ふつうの文字", 14)')
        prs = Presentation(str(deck))
        shapes = prs.slides[1].shapes
        lost, turned = (shapes.add_textbox(Inches(8), Inches(y), Inches(2), Inches(0.4)) for y in (3, 5))
        for shp, text in ((lost, '位置が無い'), (turned, '回した文字')):
            shp.text_frame.text = text
        lost._element.spPr.remove(lost._element.spPr.find('{http://schemas.openxmlformats.org/drawingml/2006/main}xfrm'))
        turned.rotation = 30
        turned.text_frame.paragraphs[0]._p.addprevious(turned._element.makeelement('comment', {}))
        turned._element.txBody.remove(turned._element.txBody.find('comment'))
        prs.save(str(deck))
        self.assertEqual({f for f in self.codes(deck) if f[1] == 'UNCHECKED'}, {('WARN', 'UNCHECKED', 2)})

    def test_source_links_stay_on_their_words(self):
        # _ だけ書体を替えるために文字を分けたら、リンクが1つずつ後ろの語にずれた
        from pptx import Presentation
        deck = self.build('s = frame("章", "出典", source=[("build_deck.py の書き方", "https://example.com/build"), ("／", None), ("AGENTS.md", "https://example.com/agents")])')
        shape = next(x for x in Presentation(str(deck)).slides[2].shapes if x.name == 'SOURCE')
        linked = {}
        for r in shape.text_frame.paragraphs[0].runs:
            linked[r.hyperlink.address] = linked.get(r.hyperlink.address, '') + r.text
        self.assertEqual({k: v for k, v in linked.items() if k},
                         {'https://example.com/build': 'build_deck.py の書き方', 'https://example.com/agents': 'AGENTS.md'})

    def test_break_only_change_is_listed_apart(self):
        text = 'c.rect(3, 3, 3.0, 0.9, fill="panel", line="primary", text="{}", size=14)'
        base, hand, space = (self.build(text.format(t), f'{n}.pptx') for n, t in (
            ('base', 'use GitHub Copilot'), ('hand', 'use\\vGitHub Copilot'), ('space', 'use GitHubCopilot')))
        diff = lambda *a: self.run_py(SLIDES/'scripts/diff_deck.py', *a)
        for a, b, code, kind in ((base, hand, 1, 'BREAK 1'), (hand, base, 0, '0'), (base, space, 1, 'TEXT 1')):
            r = diff(a, b)
            self.assertEqual((r.returncode, r.stdout.strip().splitlines()[-1]), (code, f'件数: {kind}'))
        self.assertEqual(diff(base, hand, '--allow', '9').returncode, 0)      # 変えていないスライドの確認では、改行だけの違いを数えない
        self.assertEqual(diff(base, space, '--allow', '9').returncode, 1)

    def test_rebuild_keeps_hand_edited_deck(self):
        # PowerPoint で直された deck.pptx を、作り直しが警告なしで上書きしていた
        from pptx import Presentation
        body = 'c.rect(3, 3, 3.0, 0.9, fill="panel", line="primary", text="箱", size=14)'
        kept = lambda: sorted(p.name for p in self.folder.rglob('*.kept-*.pptx'))
        deck = self.build(body)
        self.build(body)
        self.assertEqual(kept(), [])                         # 作ったままなら残さない
        prs = Presentation(str(deck))
        prs.slides[1].shapes[0].left += 914400
        prs.save(str(deck))
        edited = deck.read_bytes()
        self.build(body)
        self.assertEqual(kept(), ['deck.kept-1.pptx'])
        self.assertEqual((deck.parent/'deck.kept-1.pptx').read_bytes(), edited)
        self.assertNotEqual(deck.read_bytes(), edited)
        (deck.parent/'deck.pptx.sha256').unlink()            # 記録が無ければ手直しの疑いとして残す
        self.build(body)
        self.assertEqual(kept(), ['deck.kept-1.pptx', 'deck.kept-2.pptx'])

    def test_diff_reports_look_order_and_slide_changes(self):
        # 画像の差し替え・リンク先・矢印の向き・回転・非表示・重なり順・背景の手直しが「違いなし」になっていた
        from pptx import Presentation
        from pptx.enum.text import PP_ALIGN
        from PIL import Image
        for color in ('red', 'blue'):
            Image.new('RGB', (40, 20), color).save(self.folder/f'{color}.png')
        deck = self.build('for i in range(4):\n    c.rect(1 + i * 2.5, 3, 2.0, 0.9, fill="panel", line="primary", text=f"箱{i}", size=14)\n'
                          'c.line(1, 5, 4, 5, head=True)')
        prs = Presentation(str(deck))
        prs.slides[1].shapes.add_picture(str(self.folder/'red.png'), 914400, 5486400)
        base, hand = self.folder/'base.pptx', self.folder/'hand.pptx'
        prs.save(str(base))
        diff = lambda: self.run_py(SLIDES/'scripts/diff_deck.py', base, hand).stdout
        prs.save(str(hand))
        self.assertIn('件数: 0', diff())
        slide = prs.slides[1]
        boxes = [x for x in slide.shapes if x.has_text_frame and x.text_frame.text.startswith('箱')]
        pic = slide.shapes[-1]
        pic._element.blipFill.blip.rEmbed = slide.part.get_or_add_image_part(str(self.folder/'blue.png'))[1]
        boxes[0].rotation = 20
        boxes[1]._element.nvSpPr.cNvPr.set('hidden', '1')
        boxes[2].text_frame.paragraphs[0].alignment = PP_ALIGN.RIGHT
        boxes[2].text_frame.paragraphs[0].runs[0].font.italic = True
        boxes[3].text_frame.paragraphs[0].runs[0].hyperlink.address = 'https://example.com/x'
        head = next(e for x in slide.shapes for e in x._element.iter('{http://schemas.openxmlformats.org/drawingml/2006/main}tailEnd'))
        head.set('type', 'none')
        head.getparent().set('w', '50000')
        slide.shapes._spTree.append(boxes[3]._element)
        slide._element.set('show', '0')
        slide.background.fill.solid()
        prs.save(str(hand))
        out = diff()
        for word in ('画像', '回転', '非表示', '文字揃え', '斜体と下線', 'リンク先', '矢印', '線の太さ', 'ORDER', 'SLIDE_LOOK: 非表示', 'SLIDE_LOOK: 背景'):
            self.assertIn(word, out)

    def test_svg_keeps_one_line_label_like_pptx(self):
        # 箱の中の1行のラベルが、SVG でだけ途中で割れていた
        self.build('c.rect(3, 3, 1.3, 0.5, fill="panel", line="primary", text="SpeedCtrlSetSpeed", size=14)\n'
                   'c.text(3, 4, 2.0, 1.0, "長い説明の文は枠の幅で折り返して複数の行になる", size=14)\n'
                   'open("fig.svg", "w", encoding="utf-8").write(c.to_svg())')
        svg = (self.folder/'fig.svg').read_text(encoding='utf-8')
        self.assertIn('>SpeedCtrlSetSpeed<', svg)
        self.assertNotIn('枠の幅で折り返して複数の行になる', svg)


if __name__ == '__main__':
    unittest.main(verbosity=2)
