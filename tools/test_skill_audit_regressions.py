"""スキルのスクリプトの回帰検査。直した不具合（検査の誤合格、途中失敗、データの消失など）を入力ごと残してある。

使い方（リポジトリ直下で）:
    python tools/test_skill_audit_regressions.py -j 4            全クラスを4並行で（1〜2分）
    python tools/test_skill_audit_regressions.py [クラス名 ...]   1つのプロセスで順に。クラス名を書けばその分だけ

終了コード: 0 = 全件成功 / 1 = 失敗あり

外部への通信は全てモックで、鍵も要らない。このファイル自身は標準ライブラリだけで動くが、Excel・Word・PowerPoint・
PDF・スライドのクラスは openpyxl・python-docx・python-pptx・pypdf などが要り、無ければスキップする。一部は
LibreOffice か MS Office、draw.io デスクトップ版を起動する（これも無ければスキップ）。

スキル → クラス:
    agents-md-advisor・implementation-plan-grill など、スクリプトの無いスキル → なし
    ai-driven-dev → DevLedgerTests DevReviewLogTests SurveyRepoTests
    cpp14-code-review → CodeReviewTests LedgerTests CppScriptTests
    cpp14-defect-analysis → DefectAnalysisTests LedgerTests
    nextdesign-cpp14-implementation → NextDesignTests SharedReadingTests LedgerTests CppScriptTests
    nextdesign-extension → ExtensionManifestTests
    cpp14-rule-reference → RuleIndexTests
    cpp14-unit-test → UnitTestSkillTests
    drawio-diagram → DrawioTests、アップロード版 → DrawioPreviewTests
    footage-edit → FootageEditTests（ffmpeg が無ければスキップ）
    manual-test-sheet → ManualTestSheetTests
    logical-communication → StructureCheckTests
    markdown-doc → MermaidCheckTests KnowhowTests
    narrated-video → NarratedVideoTests
    notion-api → NotionTests NotionMarkdownTests NotionMdTests NotionGrepTests
    operate-excel → ExcelTests、operate-pdf → PdfTests、operate-powerpoint → PowerPointTests、operate-word → WordTests
    reveal-file → RevealFileTests
    second-opinion → ClaudeTests ClaudeConsultTests CodexConsultTests AntigravityTests AntigravityConsultTests ConsoleEncodingTests
    session-history-mining → HistoryMiningTests ClaudeProjectsHistoryTests CodexHistoryTests
    skill-portfolio-audit → AuditTests
    static-analysis-triage → StaticTriageTests
    technical-research → CitationTests
    ui-visual-verify → LedgerTests
    visual-pptx-slides → SlideLayoutTests
    workflow-skill-architect → ValidatorTests ArchitectToolTests
    youtube-member-summary → YoutubeSummaryTests
    tools/pack_skill.py → PackSkillTests
"""
import argparse
import base64
import contextlib
import datetime
import importlib.util
import http.client
import inspect
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import wave
import zipfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class Lazy:
    """最初に使うときに読み込むスクリプト。1本の文法エラーで、関係のないクラスまで止めないため。"""
    def __init__(self, relative):
        self.__dict__['path'] = ROOT / 'skills' / relative

    def module(self):
        path, name = self.path, self.path.stem
        if name in sys.modules and getattr(sys.modules[name], '__file__', None) != str(path):
            name = f'{path.parts[-3]}/{name}'   # 別のスキルにある同じ名前のスクリプト（render.py など）
        if name not in sys.modules:
            if str(path.parent) not in sys.path:
                sys.path.insert(0, str(path.parent))
            spec = importlib.util.spec_from_file_location(name, path)
            sys.modules[name] = module = importlib.util.module_from_spec(spec)
            try:
                spec.loader.exec_module(module)
            except BaseException:
                del sys.modules[name]
                raise
        return sys.modules[name]

    def __getattr__(self, name):
        return getattr(self.module(), name)

    def __setattr__(self, name, value):
        setattr(self.module(), name, value)

    def __delattr__(self, name):
        delattr(self.module(), name)


def run_py(script, *args, **kwargs):
    """スクリプトを別プロセスで動かす。出力の文字コードを固定するので、日本語の指摘も読める。"""
    env = dict(os.environ, PYTHONIOENCODING='utf-8', **kwargs.pop('env', {}))
    return subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, text=True,
                          encoding='utf-8', env=env, stdin=subprocess.DEVNULL, **kwargs)


trace = Lazy('nextdesign-cpp14-implementation/scripts/check_traceability.py')
audit = Lazy('skill-portfolio-audit/scripts/audit_skills.py')
claude = Lazy('second-opinion/scripts/ask_claude.py')
agy = Lazy('second-opinion/scripts/ask_antigravity.py')
codex = Lazy('second-opinion/scripts/ask_codex.py')
history = Lazy('session-history-mining/scripts/extract_history.py')
notion = Lazy('notion-api/scripts/notion_page.py')
notion_md = Lazy('notion-api/scripts/notion_md.py')
notion_grep = Lazy('notion-api/scripts/notion_grep.py')
recalc = Lazy('operate-excel/scripts/recalc_check.py')
mermaid_check = Lazy('markdown-doc/scripts/check_mermaid.py')
layout_check = Lazy('drawio-diagram/scripts/check_layout.py')
slide_render = Lazy('visual-pptx-slides/scripts/render.py')
trigger_eval = Lazy('workflow-skill-architect/scripts/run_trigger_eval.py')
ARCHITECT = ROOT/'skills/workflow-skill-architect'
DESKTOP_ARCHITECT = ROOT/'desktop-skills/workflow-skill-architect'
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
        result = run_py(ROOT/'skills'/skill/'scripts'/script, p)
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
                p = self.file('trace.md', '| ID | 状態 | 対応/理由 |\n|---|---|---|\n| R-01 | ' + status + ' | 直した |\n')
                rep = trace.Report()
                counts = trace.check_review_log(p, rep)
                self.assertEqual(not rep.errors, valid, rep.errors)
                self.assertEqual(counts['closed'], int(valid))

    def test_trace_empty_or_duplicate(self):
        done = '| R-01 | fixed | 直した |\n'
        template = (ROOT/'skills/nextdesign-cpp14-implementation/assets/templates/review-log.md').read_text(encoding='utf-8')
        for text in ['', done * 2, done + '\n| R-02 | open | |\n', done + 'R-02 | open | |\n', '| R-01 | fixed | |\n',
                     '| R-01 | fixed | a | b |\n', '| R-01 | 不明 | a |\n']:
            p = self.file('trace.md', '| ID | 状態 | 対応/理由 |\n|---|---|---|\n' + text)
            rep = trace.Report()
            trace.check_review_log(p, rep)
            self.assertTrue(rep.errors, text)
        rep = trace.Report()
        trace.check_review_log(self.file('trace.md', template), rep)   # 雛形をコピーしただけの記録
        self.assertTrue(rep.errors)

    def test_ui_short_row_after_valid(self):
        valid = '| UI-001 | 指摘 | 対象 | 前 | 変更 | 後 | before.png | after.png | 1 | deferred | 利用者が保留 |\n'
        self.run_ledger('ui-visual-verify', 'check_ui_ledger.py', valid, 0)
        self.run_ledger('ui-visual-verify', 'check_ui_ledger.py', valid + '| UI-002 | open |\n', 1, '列数が不正')
        self.run_ledger('ui-visual-verify', 'check_ui_ledger.py', valid + valid, 1, 'IDが重複')

    def test_ui_rows_are_never_skipped(self):
        # ID の形が違う行・空行で途切れた先の行を読み飛ばして「合格」にしていた
        head = '| ID | 指摘 | 対象 | 前 | 変更 | 後 | before | after | 周回 | 状態 | 備考 |\n' + '|---' * 11 + '|\n'
        done = '| UI-001 | 指摘 | 対象 | 前 | 変更 | 後 | b.png | a.png | 1 | deferred | 保留の理由 |\n'
        left = '| %s | 指摘 | 対象 | 前 | | | | | 0 | open | |\n'
        for text, msg in [(head + done + left % 'UI002', 'の形にする'), (head + done + left % '**UI-002**', 'の形にする'),
                          (head + done + left % '', 'の形にする'), (head + done + '\n' + left % 'UI-002', 'open が残っている')]:
            with self.subTest(text=text[-60:]):
                self.run_ledger('ui-visual-verify', 'check_ui_ledger.py', text, 1, msg)
        escaped = done.replace('保留の理由', '`a \\| b` は仕様')
        conditions = '| 項目 | 値 |\n|---|---|\n| 対象 URL | x |\n\n'
        self.run_ledger('ui-visual-verify', 'check_ui_ledger.py', conditions + head + escaped, 0)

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

    def test_readme_table_without_line_counts_does_not_hide_the_list(self):
        # 載せ先の表（行数の列が無い）が収録表の行を上書きし、9本の行数のずれと漏れを見逃していた
        text = '---\nname: %s\ndescription: 調査するときに使う。\n---\n'
        for name in ('demo', 'left-out'):
            self.file('skills/%s/SKILL.md' % name, text % name)
        readme = self.file('README.md', '| `demo` | 用途 | 99行 |\n\n| スキル | 載せ先 |\n|---|---|\n| `demo` | 両方 |\n| `left-out` | 両方 |\n')
        out = self.folder/'out.json'
        r = run_py(ARCHITECT.parent/'skill-portfolio-audit/scripts/audit_skills.py', self.folder/'skills', '--readme', readme, '-o', out)
        self.assertEqual(r.returncode, 0, r.stdout)
        report = json.loads(out.read_text(encoding='utf-8'))['readme']
        self.assertEqual(report['line_mismatch'], [{'skill': 'demo', 'readme': 99, 'actual': 4}])
        self.assertEqual(report['missing_in_readme'], ['left-out'])

    def test_one_unreadable_skill_does_not_stop_the_others(self):
        self.file('skills/good/SKILL.md', '---\nname: good\ndescription: 調査するときに使う。\n---\n')
        bad = self.file('skills/bad/SKILL.md', '')
        bad.write_bytes('---\nname: bad\ndescription: 日本語\n---\n'.encode('cp932'))
        r = run_py(ARCHITECT.parent/'skill-portfolio-audit/scripts/audit_skills.py', self.folder/'skills')
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn('UTF-8 で保存し直す', r.stdout)
        self.assertIn('スキル 1 件', r.stdout)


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
                        patch.object(claude, 'run_cli', return_value=response) as run, \
                        contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    code = claude.main(['--prompt-file', str(q), '--out', str(out), '--cd', str(self.folder)])
                self.assertEqual(code, 0 if success else 1)
                self.assertEqual(Path(run.call_args.args[2]), self.folder)
                if success:
                    self.assertEqual(out.read_text(encoding='utf-8').strip(), '独立した回答')


class FakeCliCase(TemporaryCase):
    """相談スクリプトを、偽の CLI を PATH の先頭に置いて別プロセスで動かす。"""

    def fake_cli(self, name, code):
        """npm の CLI と同じく、起動用のファイルと本体の2段にする。"""
        body = self.file('bin/%s_fake.py' % name, 'import json, os, subprocess, sys, time\n' + code)
        if os.name == 'nt':
            self.file('bin/%s.cmd' % name, '@"%s" "%s" %%*\n' % (sys.executable, body))
        else:
            self.file('bin/' + name, '#!/bin/sh\n"%s" "%s" "$@"\n' % (sys.executable, body)).chmod(0o755)

    def ask(self, script, *args, question='根拠を示して検討してください。', env=None):
        q = self.folder/'q.md'
        if question is not None:
            self.file('q.md', question)
        (self.folder/'src').mkdir(exist_ok=True)
        path = str(self.folder/'bin') + os.pathsep + os.environ['PATH']
        return run_py(ROOT/'skills/second-opinion/scripts'/script, '--prompt-file', q, '--out', self.folder/'a.md',
                      '--cd', self.folder/'src', *args, env=dict(env or {}, PATH=path))


class CodexConsultTests(FakeCliCase):
    ANSWER = """out = sys.argv[sys.argv.index('-o') + 1]
open(out, 'w', encoding='utf-8').write('独立した回答')
"""

    def test_timeout_stops_the_whole_process_tree(self):
        self.fake_cli('codex', "time.sleep(15)\n")
        start = time.monotonic()
        r = self.ask('ask_codex.py', '--timeout', 2)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn('タイムアウト（2 秒）', r.stderr)
        self.assertLess(time.monotonic() - start, 10)

    def test_reconnect_notice_does_not_discard_the_answer(self):
        self.fake_cli('codex', self.ANSWER + """for ev in ({'type': 'thread.started', 'thread_id': 't1'}, {'type': 'error', 'message': 'reconnecting'}):
    print(json.dumps(ev))
""")
        r = self.ask('ask_codex.py')
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 't1'), r.stderr)
        self.assertIn('reconnecting', r.stderr)
        self.fake_cli('codex', self.ANSWER + "print(json.dumps({'type': 'turn.failed'}))\n")
        self.assertEqual(self.ask('ask_codex.py').returncode, 1)

    def test_bad_question_file_is_usage_error_and_is_kept(self):
        self.fake_cli('codex', self.ANSWER)
        q = self.file('q.md', '質問')
        r = self.ask('ask_codex.py', '--out', q)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(q.read_text(encoding='utf-8'), '根拠を示して検討してください。')
        q.write_bytes('質問'.encode('cp932'))
        r = self.ask('ask_codex.py', question=None)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertNotIn('Traceback', r.stderr)


class ClaudeConsultTests(FakeCliCase):
    def test_failure_leaves_no_previous_answer(self):
        self.fake_cli('claude', "print(json.dumps({'is_error': True, 'result': '利用上限'}))\n")
        self.file('a.md', '前回の回答')
        self.assertEqual(self.ask('ask_claude.py').returncode, 1)
        self.assertFalse((self.folder/'a.md').exists())


class AntigravityConsultTests(FakeCliCase):
    def calls(self, code):
        self.fake_cli('agy', "open(os.environ['AGY_LOG'], 'a').write('x')\n" + code)
        log = self.folder/'calls.txt'
        log.write_text('')
        r = self.ask('ask_antigravity.py', env={'AGY_LOG': str(log)})
        return r, len(log.read_text())

    def test_cli_timeout_neither_switches_model_nor_saves_a_cut_answer(self):
        cut = {'status': 'SUCCESS', 'response': '途中までの', 'finished_reason': 'print_timeout'}
        for name, code in [
                ('終了コード3', "print('Error: print timeout after 600s', file=sys.stderr); sys.exit(3)\n"),
                ('SUCCESS', 'print(%r)\n' % json.dumps(cut, ensure_ascii=True))]:
            with self.subTest(form=name):
                r, count = self.calls(code)
                self.assertEqual((r.returncode, count), (1, 1), r.stderr)
                self.assertTrue(r.stderr.startswith('タイムアウト: 600秒'), r.stderr)
                self.assertFalse((self.folder/'a.md').exists())

    def test_secret_files_are_not_copied_and_are_reported(self):
        for name in ('.env', '.env.local', 'id_rsa', 'server.pem', 'id_map.cpp', 'environment.md'):
            self.file('src/' + name, 'x')
        r, _ = self.calls("print(json.dumps({'status': 'SUCCESS', 'response': ' '.join(sorted(os.listdir('.')))}))\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.folder/'a.md').read_text(encoding='utf-8').split(),
                         ['.second-opinion-question.md', 'environment.md', 'id_map.cpp'])
        self.assertIn('server.pem', r.stderr)

    def test_answer_is_kept_when_the_workspace_cannot_be_removed(self):
        # 子プロセスが作業コピーを掴んだまま残ると、Windows ではフォルダを消せない
        stop = self.folder/'stop'
        child = "import os, time\nwhile not os.path.exists(%r): time.sleep(0.05)" % str(stop)
        (self.folder/'tmp').mkdir()
        self.fake_cli('agy', """subprocess.Popen([sys.executable, '-c', %r], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print(json.dumps({'status': 'SUCCESS', 'response': 'kept'}))
""" % child)
        try:
            r = self.ask('ask_antigravity.py', env=dict.fromkeys(('TEMP', 'TMP', 'TMPDIR'), str(self.folder/'tmp')))
        finally:
            stop.write_text('')
            time.sleep(0.5)  # 掴んでいた子が終わってから、テストの一時フォルダを片付ける
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.folder/'a.md').read_text(encoding='utf-8').strip(), 'kept')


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
                def fake_run(cmd, timeout, cwd):
                    ws = Path(cwd)
                    self.assertNotEqual(ws, src)
                    self.assertFalse((ws/'.git').exists())
                    self.assertIn('根拠を示して', (ws/agy.QUESTION_NAME).read_text(encoding='utf-8'))
                    (ws/'a.txt').write_text('書き換え', encoding='utf-8')
                    return subprocess.CompletedProcess(cmd, 0, json.dumps({'status': status, 'response': '独立した回答'}), '')
                with patch.object(agy.shutil, 'which', return_value='agy'), \
                        patch.object(agy, 'run_cli', side_effect=fake_run), \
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
                patch.object(agy, 'run_cli', side_effect=subprocess.TimeoutExpired('agy', 660)), \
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

    def test_scratch_folder_in_the_middle_does_not_drop_the_session(self):
        import datetime as dt
        self.log('C--proj', 'desk', [
            self.user('表の並びを直して'),
            self.user([{'type': 'tool_result', 'content': 'ok'}], cwd='D:/Temp/claude/s/1/scratchpad'),
            self.user('まだ直っていない')])
        rows, skipped = history.read_claude_projects(str(self.folder/'projects'), dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1))
        self.assertEqual(([r['text'] for r in rows], skipped), (['表の並びを直して', 'まだ直っていない'], 0))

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

    def test_line_separator_inside_a_message_is_not_a_new_record(self):
        self.session('sep', 'cli', [self.user(self.now(), self.text('貼り付けた文\u2028二行目です'))])
        self.assertEqual([x['text'] for x in self.read()], ['貼り付けた文\u2028二行目です'])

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
        return run_py(EXCEL/'scripts'/script, *args)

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

    def test_empty_value_of_uncalculated_formula_is_counted(self):
        # openpyxl は未計算の数式に空の <v></v> を書く。計算済みと数え、再計算の失敗を合格にしていた
        p = self.book('<c r="A1"><f>B1*2</f><v></v></c><c r="B1" t="str"><f>IF(C1,"",1)</f><v></v></c>')
        self.assertEqual(recalc.scan(p)[:2], (2, 1))

    @unittest.skipUnless(sys.platform == 'win32', 'Windows ではない')
    def test_recalc_reports_circular_reference_and_reads_read_only_file(self):
        p = self.book('<c r="A1"><v>1</v></c><c r="B1"><f>SUM(A1:B1)</f></c>')
        with zipfile.ZipFile(p, 'a') as z:
            z.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                       '<Default Extension="xml" ContentType="application/xml"/><Default Extension="rels" '
                       'ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/xl/workbook.xml" '
                       'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override '
                       'PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                       'spreadsheetml.worksheet+xml"/></Types>')
            z.writestr('_rels/.rels', self.RELS.replace('worksheets/sheet1.xml', 'xl/workbook.xml').replace(
                'Type="worksheet"', 'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"'))
        with zipfile.ZipFile(p) as src, zipfile.ZipFile(self.folder/'ok.xlsx', 'w') as dst:
            for name in src.namelist():
                dst.writestr(name, src.read(name).replace(
                    b'Type="worksheet"', b'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"'))
        p = self.folder/'ok.xlsx'
        os.chmod(p, 0o444)     # 読み取り専用のままだと Excel の Save が黙って何もせず、合格にしていた
        self.addCleanup(os.chmod, p, 0o666)
        result = self.run_script('recalc_check.py', p, '--engine', 'office')
        if result.returncode == 3:
            self.skipTest('Excel が使えない: ' + result.stderr[:80])
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        out = json.loads(result.stdout)
        self.assertEqual((out['circular'], out['errors'], out['uncalculated']), (['表!B1'], [], 0))

    def test_protected_book_is_explained_by_every_script(self):
        p = self.folder/'pw.xlsx'
        p.write_bytes(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1' + bytes(600))     # 保護されたブックは zip ではない
        result = self.run_script('recalc_check.py', p)
        self.assertEqual(result.returncode, 2)
        self.assertIn('保護', result.stderr)
        if HAS_OPENPYXL:
            result = self.run_script('diff_xlsx.py', p, p)     # Traceback のうえ、終了コードは「差分あり」と同じ 1 だった
            self.assertEqual(result.returncode, 2)
            self.assertNotIn('Traceback', result.stderr)

    @unittest.skipUnless(HAS_OPENPYXL, 'openpyxl が無い')
    def test_inspect_names_what_saving_would_drop(self):
        import openpyxl
        p, q = self.folder/'plain.xlsx', self.folder/'risky.xlsx'
        wb = openpyxl.Workbook()
        wb.active['A1'] = '赤い字を含む文'
        wb.save(p)
        self.assertIn('失われる要素: 検出なし', self.run_script('inspect_xlsx.py', p).stdout)
        rich = ('<r><rPr><color rgb="FFFF0000"/></rPr><t>赤い字</t></r><r><t>を含む文</t></r>'
                '<rPh sb="0" eb="1"><t>アカ</t></rPh>')
        with zipfile.ZipFile(p) as src, zipfile.ZipFile(q, 'w') as dst:
            for name in src.namelist():
                data = src.read(name).decode('utf-8')
                if name == 'xl/worksheets/sheet1.xml':     # Excel が書く形（文字列は sharedStrings）にする
                    data = re.sub(r't="inlineStr">.*?</c>', 't="s"><v>0</v></c>', data, flags=re.S)
                    data = data.replace('</worksheet>', '<picture r:id="rId9" xmlns:r="x"/></worksheet>')
                dst.writestr(name, data)
            dst.writestr('xl/sharedStrings.xml', '<sst><si>%s</si></sst>' % rich)
            dst.writestr('xl/diagrams/data1.xml', '<x/>')
            dst.writestr('xl/embeddings/oleObject1.bin', 'x')
            dst.writestr('xl/metadata.xml', '<x/>')
            dst.writestr('xl/media/image1.emf', 'x')
            dst.writestr('xl/drawings/drawing1.xml', '<xdr:wsDr xmlns:xdr="d"><xdr:cxnSp></xdr:cxnSp></xdr:wsDr>')
        items = '\n'.join(Lazy('operate-excel/scripts/inspect_xlsx.py').at_risk_items(str(q)))
        for word in ('一部だけの書式', 'ふりがな', '背景画像', 'SmartArt', '埋め込みオブジェクト', '動的配列', 'EMF', '図形・線'):
            self.assertIn(word, items)

    @unittest.skipUnless(HAS_OPENPYXL, 'openpyxl が無い')
    def test_diff_sees_settings_and_lost_parts(self):
        import openpyxl
        from openpyxl.comments import Comment
        from openpyxl.styles import Alignment
        from openpyxl.worksheet.datavalidation import DataValidation

        def book(name, change):
            wb = openpyxl.Workbook()
            ws = wb.active
            ws['A1'], ws['A2'] = '見出し', 1
            ws['A2'].comment = Comment('確認すること', 'a')
            ws['A1'].hyperlink = 'https://example.com/a'
            rule = DataValidation(type='list', formula1='"可,否"')
            rule.add('B1')
            ws.add_data_validation(rule)
            ws.auto_filter.ref = 'A1:A2'
            change(wb, ws, rule)
            path = self.folder/name
            wb.save(path)
            return path

        before = book('before.xlsx', lambda wb, ws, rule: None)
        self.assertEqual(self.run_script('diff_xlsx.py', before, book('same.xlsx', lambda *a: None)).returncode, 0)

        def change(wb, ws, rule):
            ws['A2'].comment = None
            ws['A1'].hyperlink.target = 'https://example.com/b'
            rule.formula1 = '"可,否,保留"'
            ws.auto_filter.ref = None
            ws.page_setup.orientation = 'landscape'
            ws.oddHeader.center.text = '社外秘'
            ws.protection.sheet = True
            ws['A1'].alignment = Alignment(textRotation=255)
        result = self.run_script('diff_xlsx.py', before, book('after.xlsx', change))
        self.assertEqual(result.returncode, 1, result.stderr)
        for word in ('ハイパーリンク: 1 件 → 1 件（中身が違う）', 'コメント: 1 件 → 0 件', '入力規則: 1 件 → 1 件（中身が違う）',
                     '印刷設定', 'ヘッダー・フッター', 'オートフィルタ', 'シート保護: False → True', '| A1 |'):
            self.assertIn(word, result.stdout)

        shaped = self.folder/'shaped.xlsx'
        with zipfile.ZipFile(before) as src, zipfile.ZipFile(shaped, 'w') as dst:
            for name in src.namelist():
                dst.writestr(name, src.read(name))
            dst.writestr('xl/drawings/drawing9.xml', '<xdr:wsDr xmlns:xdr="d"><xdr:sp></xdr:sp><xdr:sp></xdr:sp></xdr:wsDr>')
        result = self.run_script('diff_xlsx.py', shaped, before)
        self.assertIn('図形・テキストボックス: 2 → 0', result.stdout)

        from openpyxl.cell.rich_text import CellRichText, TextBlock
        from openpyxl.cell.text import InlineFont

        def rich(wb, ws, rule):
            ws['A1'] = CellRichText('期限は ', TextBlock(InlineFont(b=True, color='FFFF0000'), '12/31'), ' 必着')
        kept, lost = book('rich.xlsx', rich), self.folder/'lost.xlsx'
        wb = openpyxl.load_workbook(kept, rich_text=True)
        wb.save(kept)     # rich_text=True で開けば残る
        self.assertEqual(self.run_script('diff_xlsx.py', kept, book('rich2.xlsx', rich)).returncode, 0)
        openpyxl.load_workbook(kept).save(lost)
        self.assertIn('セルの中の一部だけの書式: 1 → 0', self.run_script('diff_xlsx.py', kept, lost).stdout)

        renamed = self.run_script('diff_xlsx.py', before, book('renamed.xlsx', lambda wb, ws, rule: setattr(ws, 'title', '別名')))
        self.assertIn('中身を比べていないシート', renamed.stdout)

    @unittest.skipUnless(HAS_OPENPYXL, 'openpyxl が無い')
    def test_inspect_shows_hidden_parts_names_and_chart_sheet(self):
        import openpyxl
        from openpyxl.chart import BarChart, Reference
        from openpyxl.workbook.defined_name import DefinedName
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = '集計'
        for r in range(1, 9):
            ws.append([r, r * 2, r * 3, r * 4])
        ws.column_dimensions['B'].hidden = True
        for r in (3, 4, 5, 8):
            ws.row_dimensions[r].hidden = True
        ws.protection.sheet = True
        ws.defined_names['単価'] = DefinedName('単価', attr_text="'集計'!$A$1")
        chart = BarChart()
        chart.add_data(Reference(ws, min_col=1, min_row=1, max_row=8))
        wb.create_chartsheet('グラフ1').add_chart(chart)
        path = self.folder/'hidden.xlsx'
        wb.save(path)
        result = self.run_script('inspect_xlsx.py', path)
        self.assertEqual(result.returncode, 0, result.stderr)
        for word in ('非表示: 列 B / 行 3:5, 8', 'シート保護: あり', '名前付き範囲: 集計!単価', 'グラフ1（グラフシート）'):
            self.assertIn(word, result.stdout)
        result = self.run_script('inspect_xlsx.py', path, '--sheet', 'グラフ1')
        self.assertEqual(result.returncode, 2)
        self.assertNotIn('Traceback', result.stderr)
        self.assertEqual(self.run_script('diff_xlsx.py', path, path).returncode, 0)     # グラフシートで落ちていた


@unittest.skipUnless(HAS_PPTX, 'python-pptx が無い')
class PowerPointTests(TemporaryCase):
    DECK = PPT/'evals/files/q3_report.pptx'

    def run_script(self, *args):
        return run_py(PPT/'scripts/inspect_pptx.py', *args)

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

    def test_smartart_chart_math_box_and_comments_are_reported(self):
        # python-pptx が文字を返さない要素。以前は種類も文字も出さず、要約から抜け落ちた
        from pptx import Presentation
        from pptx.chart.data import CategoryChartData
        from pptx.enum.chart import XL_CHART_TYPE
        from pptx.opc.package import Part
        from pptx.opc.packuri import PackURI
        from pptx.oxml import parse_xml
        from pptx.util import Mm
        rel = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
        ns = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
              'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:r="%s" '
              'xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram"' % rel)
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        data = (f'<dgm:dataModel {ns}><dgm:ptLst><dgm:pt><dgm:t><a:p><a:r><a:t>受付は総務部</a:t></a:r></a:p></dgm:t></dgm:pt>'
                '</dgm:ptLst></dgm:dataModel>').encode()
        art = Part(PackURI('/ppt/diagrams/data1.xml'),
                   'application/vnd.openxmlformats-officedocument.drawingml.diagramData+xml', slide.part.package, data)
        slide.shapes._spTree.append(parse_xml(
            f'<p:graphicFrame {ns}><p:nvGraphicFramePr><p:cNvPr id="4" name="図表 3"/><p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>'
            '<p:xfrm><a:off x="0" y="0"/><a:ext cx="720000" cy="720000"/></p:xfrm><a:graphic><a:graphicData '
            'uri="http://schemas.openxmlformats.org/drawingml/2006/diagram"><dgm:relIds r:dm="%s"/></a:graphicData></a:graphic>'
            '</p:graphicFrame>' % slide.part.relate_to(art, rel + '/diagramData')))
        box = ('<p:sp><p:nvSpPr><p:cNvPr id="6" name="数式のある枠"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/>'
               '<a:p><a:r><a:t>%s</a:t></a:r></a:p></p:txBody></p:sp>')
        slide.shapes._spTree.append(parse_xml(
            f'<mc:AlternateContent {ns} xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"><mc:Choice Requires="a14" '
            f'xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main">{box % "上限は V=5.5"}</mc:Choice>'
            f'<mc:Fallback>{box % " "}</mc:Fallback></mc:AlternateContent>'))
        series = CategoryChartData()
        series.categories = ['東', '西']
        series.add_series('売上', (12, 34))
        slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Mm(100), Mm(100), Mm(100), Mm(60), series)
        comments = Part(PackURI('/ppt/comments/comment1.xml'),
                        'application/vnd.openxmlformats-officedocument.presentationml.comments+xml', slide.part.package,
                        f'<p:cmLst {ns}><p:cm><p:text>差し替える</p:text></p:cm></p:cmLst>'.encode())
        slide.part.relate_to(comments, rel + '/comments')
        path = self.folder/'要素.pptx'
        prs.save(path)
        out = self.run_script(path).stdout
        for word in ('コメント: 1 件', 'SmartArt 「図表 3」', '受付は総務部', '売上: 東=12.0, 西=34.0',
                     '読めない形式の図形 「数式のある枠」', '上限は V=5.5'):
            self.assertIn(word, out)
        self.assertIn('検査できない図形が 1 個', self.run_script(path, '--check').stdout)


@unittest.skipUnless(HAS_DOCX, 'python-docx が無い')
class WordTests(TemporaryCase):
    MANUAL = WORD/'evals/files/manual.docx'

    def run_script(self, name, *args):
        return run_py(WORD/'scripts'/name, *args)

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

    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'

    def mixed(self, name='mix.docx'):
        """本文・ふりがな・記号・数式・グラフ・コメント・プロパティのどれにも旧製品か特殊な文字がある文書"""
        import docx
        from docx.opc.packuri import PackURI
        from docx.opc.part import Part
        from docx.oxml import parse_xml
        doc = docx.Document()
        p = doc.add_paragraph('旧製品の仕様を示す。')
        doc.add_comment(p.runs[0], text='旧製品の表記を確認', author='校閲者', initials='K')
        doc.element.body.insert(1, parse_xml(
            f'<w:p {self.W}><w:r><w:t>表紙: </w:t></w:r><w:r><w:ruby><w:rubyPr/><w:rt><w:r><w:t>きゅうせいひん</w:t></w:r></w:rt>'
            '<w:rubyBase><w:r><w:t>旧製品</w:t></w:r></w:rubyBase></w:ruby></w:r></w:p>'))
        doc.element.body.insert(2, parse_xml(
            f'<w:p {self.W} xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"><w:r><w:t>同意: </w:t></w:r>'
            '<w:r><w:sym w:font="Wingdings" w:char="F0FE"/></w:r><w:r><w:t> 上限 </w:t></w:r>'
            '<m:oMath><m:r><m:t>V=5.5</m:t></m:r></m:oMath><w:r><w:sym w:font="Symbol" w:char="F0B1"/></w:r></w:p>'))
        chart = ('<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
                 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:p><a:r><a:t>旧製</a:t></a:r>'
                 '<a:r><a:t>品の売上</a:t></a:r></a:p></c:chartSpace>').encode()
        part = Part(PackURI('/word/charts/chart1.xml'),
                    'application/vnd.openxmlformats-officedocument.drawingml.chart+xml', chart, doc.part.package)
        doc.part.relate_to(part, 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/chart')
        doc.core_properties.title = '旧製品 仕様書'
        doc.save(self.folder/name)
        return self.folder/name

    def test_ruby_symbol_and_math_are_not_dropped(self):
        out = self.run_script('inspect_docx.py', self.mixed()).stdout
        for word in ('表紙: 旧製品', '同意: ☑', '上限 ［数式: V=5.5］', '［記号 Symbol F0B1］'):
            self.assertIn(word, out)
        self.assertNotIn('きゅうせいひん', out)

    def test_comments_are_listed_with_their_target(self):
        result = self.run_script('inspect_docx.py', self.mixed(), '--comments')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stdout, r'- \[\d+\] 校閲者 .*「旧製品の仕様を示す。」: 旧製品の表記を確認')
        self.assertIn('コメントは無い', self.run_script('inspect_docx.py', self.MANUAL, '--comments').stdout)

    def test_replace_reports_what_it_cannot_reach(self):
        result, out = self.replace(self.mixed(), '--find', '旧製品', '--replace', '新製品', '--allow-missing')
        self.assertTrue(out.is_file(), result.stdout + result.stderr)
        note = next(line for line in result.stdout.splitlines() if '対象外に残っている' in line)
        for part in ('word/charts/chart1.xml', 'word/comments.xml', 'docProps/core.xml', 'word/document.xml'):
            self.assertIn(part, note)
        result, _ = self.replace(self.MANUAL, '--find', 'Alpha 2', '--replace', 'Alpha 2.1')    # 新しい語が旧語を含む
        self.assertNotIn('対象外に残っている', result.stdout)

    def test_template_and_macro_documents_open(self):
        main = b'application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml'
        for suffix, kind in (('.dotx', b'application/vnd.openxmlformats-officedocument.wordprocessingml.template.main+xml'),
                             ('.docm', b'application/vnd.ms-word.document.macroEnabled.main+xml')):
            path = self.folder/('様式' + suffix)
            with zipfile.ZipFile(self.mixed()) as src, zipfile.ZipFile(path, 'w') as dst:
                for name in src.namelist():
                    dst.writestr(name, src.read(name).replace(main, kind))
            with self.subTest(suffix):
                result = self.run_script('inspect_docx.py', path)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('旧製品の仕様を示す。', result.stdout)
        protected = self.folder/'pw.docx'
        protected.write_bytes(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1' + bytes(600))
        result = self.run_script('inspect_docx.py', protected)
        self.assertEqual(result.returncode, 1)
        self.assertIn('保護', result.stderr)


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
        result = run_py(PDF/'scripts'/script, *args)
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
        mods = [Lazy('operate-pdf/scripts/%s.py' % n) for n in ('pdf_extract', 'pdf_to_png', 'pdf_ops')]
        for spec in ('9', '3-1', 'a', ',', '1-', '0', '', '1 2'):
            for parse in (mods[0].parse_pages, mods[1].parse_pages, mods[2].parse_ranges):
                with self.subTest(spec=spec), self.assertRaises(ValueError):
                    parse(spec, 4)
        # コマンドとして 2 を返し何も書かないことは、範囲外と空文字列（None と取り違えやすい）で見る
        for spec in ('9', ''):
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

    @unittest.skipUnless(sys.platform == 'win32', 'Windows ではない')
    def test_to_pdf_opens_a_copy_while_powerpoint_is_running(self):
        # 起動中の PowerPoint で同じファイルを開くと利用者の窓が返り、最後の Close で未保存の編集ごと閉じていた
        to_pdf = Lazy('operate-pdf/scripts/to_pdf.py')
        fake = r"""
function Get-Process { if ($env:FAKE_RUNNING) { 1 } }
function New-Object {
  $global:pres = [pscustomobject]@{}
  $global:pres | Add-Member ScriptMethod SaveAs { param($out, $kind) [IO.File]::WriteAllText($out, $global:opened) }
  $global:pres | Add-Member ScriptMethod Close { }
  $all = [pscustomobject]@{ Count = 1 }
  $all | Add-Member ScriptMethod Open { param($path) $global:opened = "$path|$(Test-Path -LiteralPath $path)"; $global:pres }
  $app = [pscustomobject]@{ AutomationSecurity = 0; Presentations = $all }
  $app | Add-Member ScriptMethod Quit { }
  $app
}
"""
        src = self.file('資料 [最新].pptx', 'pptx')
        for running in ('', '1'):
            with patch.object(to_pdf, 'PS_PPT', fake + to_pdf.PS_PPT), patch.dict(os.environ, FAKE_RUNNING=running):
                out = to_pdf.convert_office(src, self.folder)
            opened, existed = out.read_text(encoding='utf-8').split('|')
            self.assertEqual(existed, 'True')
            self.assertEqual(Path(opened) == src, not running)
            self.assertEqual(Path(opened).exists(), not running)      # 写しは残さない

    def test_to_pdf_decodes_cp932_output(self):
        # 日本語 Windows の PowerShell は cp932 で出力し、以前は読み取りスレッドが落ちて Traceback になった
        to_pdf = Lazy('operate-pdf/scripts/to_pdf.py')
        r = to_pdf.run([sys.executable, '-c', 'import sys; sys.stdout.buffer.write("変換失敗".encode("cp932") + b"\\xff")'])
        self.assertEqual(r.returncode, 0)
        self.assertIsInstance(r.stdout, str)

    def test_owner_only_restriction_and_stamp_as_output(self):
        from pypdf import PdfReader, PdfWriter
        source = self.FILES/'minutes.pdf'
        limited, out = self.folder/'limited.pdf', self.folder/'新しい フォルダ/split.pdf'
        w = PdfWriter(clone_from=PdfReader(source))
        w.encrypt(user_password='', owner_password='owner', algorithm='RC4-128')
        w.write(str(limited))
        r = self.run_script('pdf_ops.py', 'rotate', limited, out, '--degrees', '90')
        self.assertEqual(r.returncode, 0, r.stderr)     # 出力先のフォルダが無いだけで Traceback になっていた
        self.assertTrue(out.is_file())
        self.assertIn('制限が残らない', r.stderr)       # 黙って制限を外していた
        stamp = self.folder/'stamp.pdf'
        stamp.write_bytes((self.FILES/'stamp_confidential.pdf').read_bytes())
        before = stamp.read_bytes()
        r = self.run_script('pdf_ops.py', 'stamp', source, stamp, '--stamp', stamp)
        self.assertEqual(r.returncode, 2)               # 印の PDF を出力で上書きしていた
        self.assertEqual(stamp.read_bytes(), before)

    def test_aes_without_cryptography_is_a_missing_package(self):
        from pypdf.errors import DependencyError
        extract = Lazy('operate-pdf/scripts/pdf_extract.py')
        err = io.StringIO()
        with patch.object(extract, 'run', side_effect=DependencyError('cryptography')), contextlib.redirect_stderr(err), \
                contextlib.redirect_stdout(io.StringIO()), patch.object(sys, 'argv', ['pdf_extract.py', 'text', str(self.FILES/'minutes.pdf')]):
            self.assertEqual(extract.main(), 2)         # 「パスワードが違う」と同じ 1 で、入れるものも出さなかった
        self.assertIn('pip install cryptography', err.getvalue())

    def test_to_pdf_refuses_protected_office_file_at_once(self):
        # パスワード付きを Office で開くと、見えないダイアログで300秒止まっていた
        for name in ('pw.docx', 'pw.xlsx', 'pw.pptx'):
            p = self.folder/name
            p.write_bytes(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1' + bytes(600))
            result = self.run_script('to_pdf.py', p)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn('保護', result.stderr)


class CitationTests(TemporaryCase):
    """technical-research の引用の突き合わせ。間違いのある台帳が合格にならないことを見る。"""
    SPEC = ('診断通信仕様書 第3版\n改版履歴: 第1版 2019-04 / 第2版 2021-10 / 第3版 2023-08\n\n4.2 セキュリティアクセス\n'
            '[REQ-DIAG-012] ECU は要求を受信してから 1500 ms 以内に応答を返すこと。\n'
            '[REQ-DIAG-013] 解除済みのときは seed の全バイトを 0xFF とすること。\n'
            'S3 タイムアウトは 5000 ms とする。再送は 3 回まで行う。\n'
            'The server shall not accept a sendKey without a preceding requestSeed.\n\n'
            '表1 時間の一覧\nS3 タイムアウト\t5000\tms\n')
    GOOD = 'ECU は要求を受信してから 1500 ms 以内に応答を返すこと。'

    def verify(self, body, *sources, encoding='utf-8'):
        """(終了コード, 指摘の種類の集合, 標準出力)"""
        cite = Lazy('technical-research/scripts/verify_citations.py')
        ledger = self.folder/'ledger.md'
        ledger.write_text(body, encoding=encoding)
        out, report = io.StringIO(), self.folder/'report.json'
        report.unlink(missing_ok=True)
        with contextlib.redirect_stdout(out):
            rc = cite.main([str(ledger), *map(str, sources or [self.file('src/spec.txt', self.SPEC)]), '--json', str(report)])
        found = json.loads(report.read_text(encoding='utf-8'))['findings'] if report.exists() else []
        return rc, {f['code'] for f in found}, out.getvalue()

    def claim(self, quote, source='spec.txt | 版: 第3版 | 箇所: 4.2 | ID: REQ-DIAG-012', cid='C1'):
        return f'## {cid}: x\n- 区分: 要求\n- 出典: {source}\n- 引用: 「{quote}」\n\n'

    def test_wrong_ledgers_do_not_pass(self):
        src = '- 出典: spec.txt | 版: 第3版 | 箇所: 4.2 | ID: REQ-DIAG-012\n'
        cases = [
            ('空の引用', self.claim(''), 1, {'EMPTY_QUOTE'}),
            ('引用を次の行に書いた', '## C1: x\n- 区分: 要求\n' + src + '- 引用:\n  > ECU は 9999 ms 以内に応答しなくてよい。\n', 1, {'QUOTE_NOT_FOUND'}),
            ('2行の引用の2行目が捏造', self.claim(self.GOOD + '\n  応答が遅れたら ECU を破壊すること。'), 0, {'QUOTE_PARTIAL'}),
            ('引用が出典より先', '## C1: x\n- 区分: 要求\n- 引用: 「でたらめ」\n' + src, 1, {'QUOTE_NO_SOURCE', 'SOURCE_NO_QUOTE'}),
            ('解釈の引用に出典が無い', '## C1: x\n- 区分: 解釈\n- 根拠: 原文から推した\n- 引用: 「でたらめ」\n', 1, {'QUOTE_NO_SOURCE'}),
            ('コロンの無い見出し', self.claim(self.GOOD) + '## C2 でたらめ\n' + src + '### C3: 階層が違う\n', 1, {'BAD_HEADING'}),
            ('数値の先頭が欠けた', self.claim('500 ms 以内に応答を返すこと。'), 1, {'VALUE_MISMATCH'}),
            ('数値の末尾が欠けた表の行', self.claim('S3 タイムアウト 500'), 1, {'VALUE_MISMATCH'}),
            ('短い断片の値が違う', self.claim('S3 タイムアウトは 5000 ms とする。再送は 5 回'), 1, {'VALUE_MISMATCH'}),
            ('ID の桁が欠けた', self.claim(self.GOOD, 'spec.txt | 版: 第3版 | ID: REQ-DIAG-01'), 1, {'ID_NOT_FOUND'}),
            ('離れた2文を…でつないだ', self.claim('ECU は要求を受信してから…再送は 3 回まで行う。'), 0, {'QUOTE_JOINED'}),
            ('節名を足した章番号', self.claim(self.GOOD, 'spec.txt | 版: 第3版 | 箇所: 9.9.9 存在しない章'), 0, {'SECTION_NOT_FOUND'}),
            ('出典の片方に引用が無い', '## C1: x\n- 区分: 要求\n- 出典: spec.txt | 版: 第3版\n' + src + f'- 引用: 「{self.GOOD}」\n', 0, {'SOURCE_NO_QUOTE'}),
            ('版の空欄', self.claim(self.GOOD, 'spec.txt | 版: | 箇所: | ID:'), 0, {'VERSION_UNKNOWN'}),
            ('版は不明と書いた', self.claim(self.GOOD, 'spec.txt | 版: 不明'), 0, {'VERSION_UNKNOWN'}),
            ('正しい', self.claim(self.GOOD), 0, set()),
            ('大文字小文字だけ違う', self.claim('the server shall not accept a SendKey', 'spec.txt | 版: 第3版'), 0, set()),
        ]
        for name, body, rc, codes in cases:
            with self.subTest(name):
                got_rc, got, out = self.verify(body)
                self.assertEqual((got_rc, got), (rc, codes), out)

    def test_bom_ledger_and_missing_source(self):
        rc, codes, out = self.verify(self.claim('でたらめ') + self.claim(self.GOOD, cid='C2'), encoding='utf-8-sig')
        self.assertEqual((rc, codes), (1, {'QUOTE_NOT_FOUND'}), out)    # 1件目を読み飛ばして合格にしていた
        self.assertIn('主張 2 件', out)
        rc, codes, out = self.verify(self.claim(self.GOOD), self.folder/'srx/spec.txt')
        self.assertEqual(rc, 2)
        self.assertIn('資料が見つからない', out)

    def test_same_name_in_two_versions(self):
        for rel, nrc in (('R19-11', '0x24'), ('R22-11', '0x22')):
            self.file(f'ver/{rel}/SWS.txt', f'AUTOSAR Release {rel}\n[SWS_Dcm_00321] The Dcm module shall reject the request with NRC {nrc}.\n')
        quote = 'The Dcm module shall reject the request with NRC 0x22.'
        rc, codes, out = self.verify(self.claim(quote, 'R22-11/SWS.txt | 版: R22-11 | ID: SWS_Dcm_00321'), self.folder/'ver')
        self.assertEqual((rc, codes), (0, set()), out)
        rc, codes, out = self.verify(self.claim(quote, 'R19-11/SWS.txt | 版: R19-11'), self.folder/'ver')
        self.assertEqual((rc, codes), (1, {'QUOTE_NOT_FOUND'}), out)    # R22 の本文だけで合格にしていた
        rc, codes, out = self.verify(self.claim(quote, 'SWS.txt | 版: R22-11'), self.folder/'ver')
        self.assertEqual((rc, codes), (1, {'FILE_AMBIGUOUS'}), out)
        dump = self.folder/'dump'
        with contextlib.redirect_stdout(io.StringIO()):
            Lazy('technical-research/scripts/verify_citations.py').main(['--extract', str(dump), str(self.folder/'ver')])
        self.assertEqual(len(list(dump.iterdir())), 2)    # 後のファイルが前を上書きしない

    def test_source_text_is_read_as_people_see_it(self):
        pad = 'This paragraph only fills the page so that the text is long enough to be read. '
        cp932 = self.folder/'一覧.csv'
        cp932.write_bytes(('ID,要求\r\nREQ-1,S3 タイムアウトは 5000 ms とする。\r\n' * 4).encode('cp932'))
        hyphen = self.file('h.txt', pad + '\nThe require\u2010\nment applies to every node. The value is stored in non-\nvolatile memory.\n')
        trace_first = self.file('sws.txt', 'AUTOSAR R22-11\n6 Requirements Tracing\n[SRS_1] ... [SWS_Dcm_00033]\n' + (pad + '\n') * 60
                                + '7.4.2 SecurityAccess\n[SWS_Dcm_00033] The seed shall be 0x00 if already unlocked.\n')
        for quote, source, path in (
                ('S3 タイムアウトは 5000 ms とする。', '一覧.csv | 版: 不明 | ID: REQ-1', cp932),
                ('The requirement applies to every node.', 'h.txt | 版: 不明', hyphen),
                ('The value is stored in non-volatile memory.', 'h.txt | 版: 不明', hyphen),
                ('The seed shall be 0x00 if already unlocked.', 'sws.txt | 版: R22-11 | 箇所: 7.4.2 | ID: SWS_Dcm_00033', trace_first)):
            with self.subTest(quote):
                rc, codes, out = self.verify(self.claim(quote, source), path)
                self.assertEqual((rc, codes - {'VERSION_UNKNOWN'}), (0, set()), out)

    @unittest.skipUnless(HAS_OPENPYXL, 'openpyxl が無い')
    def test_xlsx_with_bordered_blank_cells_and_furigana(self):
        import openpyxl
        from openpyxl.styles import Border, Side
        wb = openpyxl.Workbook()
        ws = wb.active
        for row in (['ID', '備考', '要求'], ['REQ-1', None, 'S3 タイムアウトは 5000 ms とする。']):
            ws.append(row)
        for row in ws['A1:C2']:
            for cell in row:
                cell.border = Border(left=Side(style='thin'))     # Excel が保存する表は、空でも罫線のセルがある
        plain = self.folder/'一覧.xlsx'
        wb.save(plain)
        ruby = self.folder/'ruby.xlsx'
        with zipfile.ZipFile(plain) as src, zipfile.ZipFile(ruby, 'w') as dst:
            for name in src.namelist():
                data = src.read(name)
                if name == 'xl/sharedStrings.xml':
                    data = data.replace('<t>要求</t>'.encode(), '<t>要求</t><rPh sb="0" eb="2"><t>ヨウキュウ</t></rPh>'.encode())
                dst.writestr(name, data)
        for path in (plain, ruby):
            rc, codes, out = self.verify(self.claim('S3 タイムアウトは 5000 ms とする。', f'{path.name} | 版: 不明 | ID: REQ-1'), path)
            self.assertEqual((rc, codes), (0, {'VERSION_UNKNOWN'}), out)
        self.assertNotIn('ヨウキュウ', Lazy('technical-research/scripts/verify_citations.py').read_source(str(ruby))[0])

    @unittest.skipUnless(HAS_DOCX, 'python-docx が無い')
    def test_docx_deleted_text_is_not_a_source(self):
        import docx
        from docx.oxml import parse_xml
        doc = docx.Document()
        doc.sections[0].header.paragraphs[0].text = '社内診断仕様書 第4版'
        doc.add_paragraph('この文書は診断通信の仕様を定める。対象は全 ECU とする。以下の値は特に断らない限り既定値である。')
        change = 'w:author="a" w:date="2026-01-01T00:00:00Z"'
        doc.element.body.insert(1, parse_xml(
            '<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:r><w:t>S3 は </w:t></w:r>'
            f'<w:del w:id="1" {change}><w:r><w:delText>3000</w:delText></w:r></w:del>'
            f'<w:ins w:id="2" {change}><w:r><w:t>5000</w:t></w:r></w:ins><w:r><w:t> ms とする。</w:t></w:r></w:p>'))
        path = self.folder/'仕様.docx'
        doc.save(path)
        for quote, rc, codes in (('S3 は 5000 ms とする。', 0, set()), ('S3 は 3000', 1, {'QUOTE_NOT_FOUND'})):
            got_rc, got, out = self.verify(self.claim(quote, '仕様.docx | 版: 第4版'), path)
            self.assertEqual((got_rc, got), (rc, codes), out)


class StructureCheckTests(TemporaryCase):
    """logical-communication の構造の検査。雛形の消し忘れや、読めない行を黙って落とさないことを見る。"""
    BASE = ('## 問い\n夜間の CAN タイムアウトの原因は何か\n\n## 読み手\n設計リーダー\n\n## 結論\n周期送信を 50 ms にした変更が原因である。\n\n'
            '## 根拠\n### 根拠1: 変更の後から増えている\n- [事実] 先月の変更後に件数が 3 倍になった（出典: ログ 11月分）\n'
            '- [分析] 増えたのは変更の週から\n\n### 根拠2: 送信量が上限に近い\n- [事実] 負荷率は 72%（出典: 測定記録）\n')

    def check(self, body, encoding='utf-8'):
        tool = Lazy('logical-communication/scripts/check_structure.py')
        path, report = self.folder/'structure.md', self.folder/'report.json'
        path.write_text(body, encoding=encoding)
        with contextlib.redirect_stdout(io.StringIO()):
            rc = tool.main([str(path), '--json', str(report)])
        found = json.loads(report.read_text(encoding='utf-8'))
        return rc, {f['code'] for f in found.get('findings', found if isinstance(found, list) else [])}

    def test_forms(self):
        more = lambda text: self.BASE + '\n' + text
        cases = [
            ('正しい', self.BASE, 0, set()),
            ('全角の角括弧', self.BASE.replace('[分析]', '［分析］'), 0, set()),
            ('空のまま残した根拠2', self.BASE.split('### 根拠2')[0] + '### 根拠2:\n- [事実] （出典: ）\n', 1, {'NO_CLAIM', 'EMPTY_ITEM', 'NO_SUPPORT'}),
            ('出典の中身が空', self.BASE.replace('出典: 測定記録', '出典: '), 0, {'NO_SOURCE'}),
            ('コロンの無い根拠3', more('### 根拠3 リセットが同時\n- [推測] リセットが先\n'), 1, {'BAD_HEADING', 'NO_SUPPORT'}),
            ('補足つきの見出し', more('### 根拠3（補足）: リセット\n- [事実] 出典が無い\n'), 0, {'NO_SOURCE'}),
            ('番号・中黒・地の文', more('### 根拠3: 装置\n1. 番号の裏付け\n・中黒の裏付け\nただの文\n- [事実] あり（出典: x）\n'), 1, {'BAD_LABEL'}),
            ('未が3件で追加分析が1件', more('### 根拠3: 装置\n- [未] 温度\n- [未] 電源\n- [未] 回数\n- [事実] y（出典: x）\n\n## 追加分析\n- 温度を測る\n'), 0, {'UNTRACKED_COUNT'}),
            ('推測だけの根拠', self.BASE.replace('[事実] 負荷率は 72%（出典: 測定記録）', '[推測] 負荷が高い'), 1, {'NO_SUPPORT'}),
        ]
        for name, body, rc, codes in cases:
            with self.subTest(name):
                self.assertEqual(self.check(body), (rc, codes))
        self.assertEqual(self.check(self.BASE, 'utf-8-sig'), (0, set()))

    def test_untouched_template_fails(self):
        template = ROOT/'skills/logical-communication/assets/templates/structure.template.md'
        rc, codes = self.check(template.read_text(encoding='utf-8'))
        self.assertEqual(rc, 1)
        self.assertLessEqual({'NO_QUESTION', 'NO_CONCLUSION', 'EMPTY_ITEM', 'NO_CLAIM'}, codes)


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
        r = run_py(self.SCRIPTS/name, *args)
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

    PORT = 'exitX=1;exitY=0.5;entryX=0;entryY=0.5;'

    def verify(self, src, *args):
        """(終了コード, 出力)。PNG を描く道具（Pillow など）が無い環境の 4 は合格とみなす"""
        code, log = self.run_script('verify.py', src, *args)
        return 0 if code == 4 else code, log

    def book(self, name, *pages):
        """[(ページの id, 名前, 部品の列)] から複数ページの図を作る"""
        return self.file(name, '<mxfile>' + ''.join(
            f'<diagram id="{pid}" name="{title}"><mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/>{"".join(cells)}'
            '</root></mxGraphModel></diagram>' for pid, title, cells in pages) + '</mxfile>')

    def test_async_only_sequence_and_blank_page_can_be_checked(self):
        # 応答の無いシーケンス図と空ページのある図は「座標を対応づけられない」で必ず止まり、後ろのページも検査しなかった
        spec = self.file('can.spec.json', json.dumps({'layout': 'sequence', 'participants': [
            {'id': 'a', 'label': '送信タスク'}, {'id': 'b', 'label': 'CAN ドライバ'}],
            'steps': [{'from': 'a', 'to': 'b', 'label': '送信要求', 'type': 'async'},
                      {'from': 'a', 'to': 'b', 'label': '周期通知', 'type': 'async'}]}, ensure_ascii=False))
        code, log = self.run_script('layout_from_spec.py', spec, '-o', self.folder/'can.drawio')
        self.assertEqual(code, 0, log)
        code, log = self.verify(self.folder/'can.drawio', '--spec', spec)
        self.assertEqual(code, 0, log)
        ok = [self.box('a', 'A', 20, 20), self.box('b', 'B', 460, 20), self.edge('e', 'a', 'b', self.PORT)]
        code, log = self.verify(self.book('blank.drawio', ('p1', '全体', ok), ('p2', 'メモ', []),
                                          ('p3', '詳細', ok + [self.box('c', 'C', 240, 20)])))
        self.assertEqual(code, 1, log)
        self.assertIn('THROUGH', log)

    def test_unconnected_lines_are_errors(self):
        line = ('<mxCell id="{0}" style="edgeStyle=orthogonalEdgeStyle;html=1;labelBackgroundColor=none;" edge="1" parent="1"{1}>'
                '<mxGeometry relative="1" as="geometry"><mxPoint x="160" y="50" as="sourcePoint"/><mxPoint x="460" y="50" as="targetPoint"/>'
                '</mxGeometry></mxCell>')
        code, log = self.verify(self.drawio('float.drawio', [
            self.box('a', 'A', 20, 20), self.box('b', 'B', 460, 20), line.format('e1', ''), line.format('e2', ' source="a"')]))
        self.assertEqual(code, 1, log)
        self.assertIn('線「e1」に source・target が無い', log)
        self.assertIn('線「e2」に target が無い', log)

    def test_text_and_link_of_a_linked_box_are_read(self):
        # リンクを付けた部品は UserObject で包まれ、文字のはみ出しも手直しも見ていなかった
        def linked(label, link):
            return (f'<UserObject id="a" label="{label}" link="{link}"><mxCell style="{self.BOX}" vertex="1" parent="1">'
                    '<mxGeometry x="20" y="20" width="60" height="30" as="geometry"/></mxCell></UserObject>')
        other = self.box('b', 'B', 460, 20)
        code, log = self.verify(self.drawio('long.drawio', [linked('とても長くて箱に入りきらない名前の部品', 'https://example.com/1'), other]))
        self.assertEqual(code, 1, log)
        self.assertIn('OVERFLOW', log)
        base = self.drawio('old.drawio', [linked('受付', 'https://example.com/1'), other])
        self.assertRegex(self.verify(self.drawio('text.drawio', [linked('確認', 'https://example.com/1'), other]), '--base', base)[1],
                         '変えた: a「確認」 の文字')
        self.assertRegex(self.verify(self.drawio('link.drawio', [linked('受付', 'https://example.com/2'), other]), '--base', base)[1],
                         '変えた: a「受付」 のリンク')

    def test_box_carrying_a_badge_is_not_a_frame(self):
        # 番号の丸を子に持つ箱を枠とみなし、線が貫いても合格にしていた
        badge = ('<mxCell id="n" value="1" style="ellipse;whiteSpace=wrap;html=1;fontSize=12;" vertex="1" parent="m">'
                 '<mxGeometry x="-10" y="-10" width="24" height="24" as="geometry"/></mxCell>')
        code, log = self.verify(self.drawio('badge.drawio', [
            self.box('a', 'A', 20, 20), self.box('m', '審査', 240, 20), badge, self.box('b', 'B', 460, 20),
            self.edge('e', 'a', 'b', self.PORT)]))
        self.assertEqual(code, 1, log)
        self.assertRegex(log, 'THROUGH .*審査')

    def test_undrawn_parts_and_groups_are_skipped(self):
        # 非表示のレイヤ・折りたたんだ枠の中・Ctrl+G の見えない枠に、突き抜けや重なりを出していた
        ends = [self.box('a', 'A', 20, 20), self.box('b', 'B', 460, 20), self.edge('e', 'a', 'b', self.PORT)]
        inner = self.box('c', 'C', 240, 20).replace('parent="1"', 'parent="{}"').format
        cases = {'非表示のレイヤ': ['<mxCell id="L" value="下書き" parent="0" visible="0"/>', inner('L')],
                 '折りたたんだ枠': [self.box('f', '枠', 200, -60, 'swimlane;whiteSpace=wrap;html=1;startSize=30;', 160, 30)
                             .replace('vertex="1"', 'vertex="1" collapsed="1"'), inner('f').replace('y="20"', 'y="80"').replace('x="240"', 'x="40"')]}
        for name, cells in cases.items():
            code, log = self.verify(self.drawio('hidden.drawio', ends + cells))
            self.assertEqual(code, 0, name + log)
        group = self.box('g', '', 300, 120, 'group', 200, 120)
        kids = [self.box('c', 'C', 20, 20).replace('parent="1"', 'parent="g"'), self.box('d', 'D', 320, 60, w=100)]
        code, log = self.verify(self.drawio('group.drawio', [group, *kids]))
        self.assertNotIn('vertex「g」', log)

    def test_line_added_to_a_diagram_drawn_on_plain_rectangles(self):
        # 背景に四角を敷いた図へ頼まれた線を足すと、敷いた四角の突き抜けで必ず不合格になっていた
        old = [self.box('frame', '検査PC', 200, 0, 'whiteSpace=wrap;html=1;verticalAlign=top;fillColor=#f5f5f5;', 460, 160),
               self.box('a', 'A', 20, 60), self.box('b', 'B', 240, 60), self.box('c', 'C', 480, 60), self.edge('e1', 'b', 'c', self.PORT)]
        base = self.drawio('old.drawio', old)
        code, log = self.verify(self.drawio('new.drawio', old + [self.edge('e2', 'a', 'b', self.PORT)]), '--base', base)
        self.assertEqual(code, 0, log)

    def test_base_matches_pages_by_id(self):
        # 先頭にページを足すと全部品が「消した」になり、ページ名を変えると前からある指摘が新しい指摘になっていた
        old = [self.box('a', '受付', 20, 20), self.box('c', '貼り紙', 240, 20), self.box('b', '確認', 460, 20), self.edge('e', 'a', 'b', self.PORT)]
        base = self.book('old.drawio', ('p1', '業務', old))
        code, log = self.verify(self.book('front.drawio', ('p0', '表紙', [self.box('z', '表紙', 20, 20)]), ('p1', '業務', old)), '--base', base)
        self.assertEqual(code, 0, log)
        self.assertIn('足した: z「表紙」\n', log)
        self.assertIn('消した: なし', log)
        code, log = self.verify(self.book('renamed.drawio', ('p1', '業務フロー', old)), '--base', base)
        self.assertEqual(code, 0, log)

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
        r = run_py(DRAWIO/'scripts/layout_from_spec.py', src, '-o', out)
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

    def test_misspelled_spec_keys_stop_the_generation(self):
        # 知らないキーを黙って捨て、中身の抜けた図が検査に合格していた
        nodes = [{'id': 'a', 'label': '開始'}, {'id': 'b', 'label': '終了'}]
        seq = {'layout': 'sequence', 'participants': nodes}
        alt = {'fragment': 'alt', 'branches': [{'guard': '成功', 'steps': [{'from': 'a', 'to': 'b', 'label': '要求'}]}]}
        for spec, word in (({**seq, 'steps': [alt]}, 'branches'),
                           ({**seq, 'steps': [{'fragment': 'alt', 'operands': [{'guard': '成功', 'messages': []}]}]}, 'messages'),
                           ({'nodes': nodes, 'edges': [{'from': 'a', 'to': 'b', 'text': '渡す'}]}, 'text'),
                           ({'nodes': nodes, 'direction': '縦'}, 'direction'), ({'participants': nodes}, 'sequence'),
                           ([], 'spec.json'), ({'nodes': [{'id': 'a', 'label': '開始', 'at': []}], 'layout': 'free'}, 'spec.json')):
            r = run_py(DRAWIO/'scripts/layout_from_spec.py', self.file('bad.spec.json', json.dumps(spec, ensure_ascii=False)), '-o', self.folder/'x.drawio')
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn(word, r.stdout)

    def test_same_spec_gives_the_same_drawing(self):
        # 行き来する2本の線の並びをメモリの番地で決めていて、同じ spec から違う図ができることがあった
        generate = Lazy('drawio-diagram/scripts/layout_from_spec.py').page_xml
        spec = {'layout': 'free', 'nodes': [{'id': 'off', 'label': '停止', 'at': [0, 0]}, {'id': 'on', 'label': '運転', 'near': {'right_of': 'off', 'gap': 180}}],
                'edges': [{'from': 'off', 'to': 'on', 'label': '電源ON'}, {'from': 'on', 'to': 'off', 'label': '電源OFF'}]}
        kept, drawn = [], set()
        for flip in (False, True) * 20:
            page = json.loads(json.dumps(spec))
            edges = [json.loads(json.dumps(e)) for e in (reversed(spec['edges']) if flip else spec['edges'])]
            page['edges'] = edges[::-1] if flip else edges
            kept.append(page)
            drawn.add('\n'.join(generate(page, 1)[0]))
        self.assertEqual(len(drawn), 1)

    def test_question_marks_of_operators_are_not_mojibake(self):
        check = Lazy('drawio-diagram/scripts/check_drawio.py')
        for text, bad in (('x ?? 0', False), ('a ??= b', False), ('本当に??', False), ('????', True), ('CAN ??', True), ('設定\ufffd', True)):
            self.assertEqual(bool(check.garbled(text)), bad, text)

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
        r = run_py(DRAWIO/'scripts/check_layout.py', doc, svg)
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
        return run_py(DRAWIO/'scripts/check_layout.py', doc, svg)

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
            return run_py(DRAWIO/'scripts/check_drawio.py', self.folder/'m.drawio').returncode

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
        verify = Lazy('drawio-diagram/scripts/verify.py')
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
        verify = Lazy('drawio-diagram/scripts/verify.py')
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
        r = run_py(DRAWIO/'scripts/export_drawio.py', out, '--page', '3', '--exe', sys.executable)
        self.assertEqual(r.returncode, 2, r.stdout)

    def test_export_launches_on_linux_as_root_without_display(self):
        # root で --no-sandbox が無いと draw.io が起動直後に落ち、終了コード 4（権限の制限）で止まっていた
        export = Lazy('drawio-diagram/scripts/export_drawio.py')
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
        export = Lazy('drawio-diagram/scripts/export_drawio.py')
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
        r = run_py(DRAWIO/'scripts/export_drawio.py', doc, '-f', 'svg', '-o', svg)
        if r.returncode == 4:
            self.skipTest('draw.io が起動できない環境')
        self.assertEqual(r.returncode, 0, r.stdout)
        r = run_py(DRAWIO/'scripts/check_layout.py', doc, svg)
        self.assertIn('HEADER   線「ng」', r.stdout)
        self.assertNotIn('線「ok」', r.stdout)


class DevLedgerTests(TemporaryCase):
    SCRIPT = ROOT/'skills/ai-driven-dev/assets/kits/task-ledger/scripts/check_ledger.py'
    HEAD = ('## 検証コマンド\n| 種類 | コマンド |\n|---|---|\n| テスト | `pytest -q` |\n\n'
            '## タスク\n| ID | タスク | 完了条件 | 状態 | 証拠 | コミット |\n|---|---|---|---|---|---|\n')

    def check(self, rows, *extra):
        p = self.file('DEV_TASKS.md', self.HEAD + rows)
        return run_py(self.SCRIPT, p, *extra)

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
        r = run_py(self.SCRIPT, p)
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
        run = lambda: run_py(self.SCRIPT, p, '--no-commit')
        self.assertEqual(run().returncode, 0, run().stdout)
        p.write_text(head + '| T1 | a | b | 完了 |  | ok | なし |\n', encoding='utf-8')
        self.assertIn('変更ファイルが空', run().stdout)

    def test_rows_after_a_gap_and_odd_rows_are_not_skipped(self):
        # 空行や2つ目の表の先にある未完了、ID が空の行、「無し」と書いた証拠を見落として合格にしていた
        done = '| T1 | a | b | 完了 | ok | 3f2a9c1 |\n'
        head2 = '\n## 後半\n| ID | タスク | 完了条件 | 状態 | 証拠 | コミット |\n|---|---|---|---|---|---|\n'
        for rows, msg in [(done + '\n| T2 | a | b | 進行中 | | |\n', 'T2 が 進行中 のまま'),
                          (done + '<!-- メモ -->\n| T2 | a | b | 未着手 | | |\n', 'T2 が 未着手 のまま'),
                          (done + head2 + '| T2 | a | b | 進行中 | | |\n', 'T2 が 進行中 のまま'),
                          (done + '| | a | b | 進行中 | | |\n', 'ID が空'),
                          ('| T1 | a | b | 完了 | 無し | 3f2a9c1 |\n', '証拠が空')]:
            with self.subTest(rows=rows[-50:]):
                r = self.check(rows)
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn(msg, r.stdout)

    def test_no_task_table_is_usage_error(self):
        p = self.file('x.md', '# 台帳\n')
        r = run_py(self.SCRIPT, p)
        self.assertEqual(r.returncode, 2, r.stdout)


class DevReviewLogTests(TemporaryCase):
    SCRIPT = ROOT/'skills/ai-driven-dev/assets/kits/review-log/scripts/check_review_log.py'
    HEAD = '| ID | 対象 | 指摘 | 対応 | 状態 |\n|---|---|---|---|---|\n'

    def check(self, text):
        p = self.file('REVIEW_LOG.md', text)
        return run_py(self.SCRIPT, p)

    def test_template_passes(self):
        r = run_py(self.SCRIPT, ROOT/'skills/ai-driven-dev/assets/kits/review-log/REVIEW_LOG.md')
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

    def test_rows_after_a_gap_and_odd_rows_are_not_skipped(self):
        done = '| R1-1 | a | b | 直した | 対応済み |\n'
        for text, msg in [(self.HEAD + done + '\n| R1-2 | a | b | | 未対応 |\n', 'R1-2 が 未対応 のまま'),
                          (self.HEAD + done + '| | a | b | | 未対応 |\n', 'ID が空'),
                          (self.HEAD + done.replace('直した', '特になし'), '対応が空'),
                          (self.HEAD + done + '\n' + self.HEAD.replace('ID', '番号') + '| R1-2 | a | b | | 未対応 |\n',
                           'ID・指摘の列が見つからない')]:
            with self.subTest(text=text[-50:]):
                r = self.check(text)
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn(msg, r.stdout)

    def test_placeholder_by_id_only(self):
        # 指摘の文面に〔が含まれていても、ID が埋まっていれば数える
        r = self.check(self.HEAD + '| R1-1 | a | 〔〕の書き方が分からない |  | 未対応 |\n| 〔R1-2〕 | 〔〕 | 〔〕 | | 未対応 |\n')
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('R1-1 が 未対応 のまま', r.stdout)
        self.assertNotIn('R1-2', r.stdout)
        selfrev = '## S1 自己レビュー\n' + self.HEAD + '| S1-1 | SKILL.md | 完了条件が曖昧 | 手順3を修正 | 対応済み |\n'
        self.assertEqual(self.check(selfrev).returncode, 0)


class SurveyRepoTests(TemporaryCase):
    def test_plan_in_ai_dev_folder_is_found(self):
        self.file('ai-dev/DEV_PLAN.md', '# 計画\n')
        self.file('pyproject.toml', '').write_bytes('[tool.ruff]\n# 日本語\n'.encode('cp932'))
        r = run_py(ROOT/'skills/ai-driven-dev/scripts/survey_repo.py', self.folder, '--json')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)['agent_docs'], ['ai-dev/DEV_PLAN.md'])


class ManualTestSheetTests(TemporaryCase):
    SHEET = ROOT/'skills/manual-test-sheet/scripts/sheet.py'

    def sheet(self, *args):
        return run_py(self.SHEET, *args)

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

    def test_rows_after_a_gap_are_read(self):
        # 空行の先の NG を読まずに「完了」と出していた。セルの中の | は列ずれになるので止める
        base = self.round1('OK', '').read_text(encoding='utf-8')
        row = '| T-03 | 本体 | 印刷 | 印刷する | 紙が出る | %s | %s |\n'
        for text in (base + '\n' + row % ('NG', '出ない'), base + '\n## 続き\n' + row % ('NG', '出ない')):
            r = self.sheet('summary', self.file('gap.md', text))
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertEqual(json.loads(r.stdout)['ng'], ['T-03'])
        self.assertEqual(self.sheet('summary', self.file('pipe.md', base + row % ('NG', 'A|B の順'))).returncode, 2)
        self.assertEqual(self.sheet('summary', self.file('nosep.md', base.replace('|---|---|---|---|---|---|---|\n', ''))).returncode, 2)

    def test_hold_needs_a_reason(self):
        r = self.sheet('summary', self.round1('保留', ''))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(json.loads(r.stdout)['hold_without_reason'], ['T-01'])
        self.assertEqual(self.sheet('summary', self.round1('保留', '機材が無い（了承済み）')).returncode, 0)

    def test_next_does_not_overwrite_a_filled_sheet(self):
        out = self.file('r2.md', '記入済み')
        self.assertEqual(self.sheet('next', self.round1(), '-o', out).returncode, 2)
        self.assertEqual(out.read_text(encoding='utf-8'), '記入済み')
        self.assertEqual(self.sheet('next', self.round1(), '-o', out, '--force').returncode, 0)

    def test_excel_csv_in_cp932_is_read(self):
        p = self.folder/'r1.csv'
        p.write_bytes('ID,区分,確認すること,手順,期待結果,結果,メモ\nT-01,本体,保存,保存する,保存される,NG,落ちた\n'.encode('cp932'))
        r = self.sheet('summary', p)
        self.assertEqual(json.loads(r.stdout)['ng'], ['T-01'], r.stdout)

    def test_csv_output_has_no_preamble(self):
        out = self.folder/'r2.csv'
        self.assertEqual(self.sheet('next', self.round1(), '-o', out).returncode, 0)
        self.assertTrue(out.read_text(encoding='utf-8-sig').startswith('ID,区分,'))
        self.assertEqual(self.sheet('summary', out).returncode, 1)


class NotionMarkdownTests(unittest.TestCase):
    def test_deep_heading_becomes_heading_3_and_nested_bold_is_flat(self):
        md2blocks = Lazy('notion-api/scripts/md2blocks.py')
        blocks = md2blocks.convert(['#### 小見出し\n', '- **a **b** c**\n', '##### さらに下\n'])
        self.assertEqual([b['type'] for b in blocks], ['heading_3', 'bulleted_list_item', 'heading_3'])
        self.assertEqual(blocks[0]['heading_3']['rich_text'][0]['text']['content'], '小見出し')
        rt = blocks[1]['bulleted_list_item']['rich_text']
        self.assertEqual([(r['text']['content'], r.get('annotations')) for r in rt], [('a b c', {'bold': True})])
        self.assertEqual(md2blocks.convert(['  #### 字下げ\n'])[0]['type'], 'paragraph')

    def outline(self, text):
        """ブロックを (種類, 文字, 子) の形にする。太字は *…*、リンクは <…> で囲む。"""
        md2blocks = Lazy('notion-api/scripts/md2blocks.py')

        def show(items):
            return ''.join('*%s*' % r['text']['content'] if (r.get('annotations') or {}).get('bold')
                           else '%s<%s>' % (r['text']['content'], r['text']['link']['url']) if r['text'].get('link')
                           else r['text']['content'] for r in items)

        def walk(blocks):
            out = []
            for b in blocks:
                body = b[b['type']]
                self.assertNotEqual(body.get('children'), [], b)
                if b['type'] == 'table':
                    out.append(('table', [[show(c) for c in row['table_row']['cells']] for row in body['children']]))
                else:
                    out.append((b['type'].replace('_list_item', ''), show(body.get('rich_text', [])), *([walk(body['children'])] if 'children' in body else [])))
            return out
        return walk(md2blocks.convert(text.splitlines(True)))

    def test_indented_lines_become_children_of_the_list_item(self):
        self.assertEqual(self.outline('1. 入れる\n   説明1\n   説明2\n\n   ```bash\n   a\n     b\n   ```\n2. 確かめる\n   - 点\n   1. 番号\n\n本文\n'), [
            ('numbered', '入れる', [('paragraph', '説明1\n説明2'), ('code', 'a\n  b')]),
            ('numbered', '確かめる', [('bulleted', '点'), ('numbered', '番号')]), ('paragraph', '本文')])
        # 全体が字下げされたリストは、項目どうしを親子にしない
        self.assertEqual(self.outline('説明:\n  - a\n  - b\n'), [('paragraph', '説明:'), ('bulleted', 'a'), ('bulleted', 'b')])

    def test_fences_close_only_with_the_same_mark(self):
        self.assertEqual(self.outline('````md\n```sh\nx\n```\n````\n後\n'), [('code', '```sh\nx\n```'), ('paragraph', '後')])
        self.assertEqual(self.outline('~~~python\n# x\n~~~\n'), [('code', '# x')])

    def test_bold_links_tables_and_quotes(self):
        self.assertEqual(self.outline('**A** と **B**\n'), [('paragraph', '*A* と *B*')])
        self.assertEqual(self.outline('[W](https://x.y/a_(b)) と ![絵](https://x.y/z.png)\n'),
                         [('paragraph', 'W<https://x.y/a_(b)> と ![絵](https://x.y/z.png)')])
        self.assertEqual(self.outline('| a | b |\n|---|---|\n| - | - |\n'), [('table', [['a', 'b'], ['-', '-']])])
        self.assertEqual(self.outline('> 一\n>\n> 二\n'), [('quote', '一'), ('quote', '二')])

    def test_command_reads_utf8_and_reports_bad_input(self):
        script = ROOT/'skills/notion-api/scripts/md2blocks.py'
        env = {k: v for k, v in os.environ.items() if not k.startswith('PYTHON')}

        def run(*args, data=b''):
            return subprocess.run([sys.executable, str(script), *args], input=data, capture_output=True, env=env)
        r = run(data='## 詳細\n'.encode('utf-8'))
        self.assertEqual(json.loads(r.stdout.decode('utf-8'))[0]['heading_2']['rich_text'][0]['text']['content'], '詳細')
        for data in ('結論\n'.encode('cp932'), b'|---|\n'):
            r = run(data=data)
            self.assertEqual(r.returncode, 2)
            self.assertNotIn(b'Traceback', r.stderr)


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
        return run_py(self.SCRIPT, *args)

    def normalize(self, answer_path, out):
        return self.run_script('normalize', '--answer', answer_path, '--url', 'https://youtu.be/x',
                               '--notebook', 'NB', '--out', out)

    def test_every_heading_variant_passes_both_checks(self):
        md2blocks = Lazy('notion-api/scripts/md2blocks.py')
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

    def test_body_text_that_looks_like_noise_is_kept(self):
        text = ('### 1) 結論\n・一文目 [1]\n### 2) トピック別の要点\n#### 1) 入口\nClose[1] > Close[2] で買う [2, 3]。2024年[2024]の例[4]。\n'
                '#### 3) 資金管理\n説明\n### 3) 専門用語・前提知識の補足\n用語\n\n■ ドローダウンは資金の減り幅\n\n続きの段落\n\n'
                '\U0001F4A1 さらに深掘りしますか？\n')
        out = self.folder/'k.md'
        r = self.normalize(self.file('k.txt', text), out)
        self.assertEqual(r.returncode, 0, r.stdout)
        md = out.read_text(encoding='utf-8')
        self.assertIn('Close[1] > Close[2] で買う。2024年[2024]の例。', md)
        self.assertIn('- **3) 資金管理**', md)
        self.assertIn('## 専門用語・前提知識の補足\n\n用語\n\n■ ドローダウンは資金の減り幅\n\n続きの段落\n', md)
        self.assertNotIn('深掘り', md)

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
        r = run_py(ROOT/'skills/workflow-skill-architect/scripts/validate_skill.py', self.folder/'s')
        self.assertNotIn('assets/game/src/main.ts', r.stdout)
        self.assertIn('assets/other.txt', r.stdout)
        self.assertIn('references/note.md', r.stdout)

    def validate(self, body='', description='雛形をコピーする。「作って」「直して」「コピーして」で使う。六十文字に届くように、もう少しだけ説明を足しておく。', encoding='utf-8'):
        p = self.file('s/SKILL.md', '')
        p.write_bytes(('---\nname: s\ndescription: %s\n---\n%s' % (description, body)).encode(encoding))
        return run_py(ARCHITECT/'scripts/validate_skill.py', self.folder/'s')

    def test_links_to_a_section_and_to_templates(self):
        self.file('s/references/a.md', '# a\n')
        r = self.validate('[手順](references/a.md#手順) を読む。\n')
        self.assertEqual(r.returncode, 0, r.stdout)
        for path in ('templates/none.md', 'examples/none.md', 'references/none.md#節'):
            self.assertIn('参照先が存在しない: ' + path.split('#')[0], self.validate('`%s` を読む。\n' % path).stdout)

    def test_unreadable_input_is_explained(self):
        self.assertEqual(run_py(ARCHITECT/'scripts/validate_skill.py', self.folder/'none').returncode, 2)
        self.assertEqual(run_py(ARCHITECT/'scripts/validate_skill.py', '--help').returncode, 0)
        for encoding, word in (('utf-8-sig', 'BOM がある'), ('cp932', 'UTF-8 で保存し直す')):
            r = self.validate(encoding=encoding)
            self.assertEqual((r.returncode, r.stderr), (1, ''))
            self.assertIn(word, r.stdout)

    def test_description_that_breaks_as_yaml_is_warned(self):
        tail = '「作って」「直して」で使う。短すぎるという別の警告が混ざらないように、六十文字に届くまで説明を足しておく。さらに少し足す。'
        for text in ('雛形: 一覧' + tail, 'a #b' + tail, '`x`' + tail, '[a]' + tail):
            self.assertIn('YAML として読むツールで', self.validate(description=text).stdout, text)
        for text in ('"雛形: 一覧%s"' % tail, 'C#・a:b・x-y' + tail):
            self.assertIn('WARN 0 件', self.validate(description=text).stdout, text)


class ArchitectToolTests(TemporaryCase):
    DESC = '雛形をコピーする。「作って」で使う。'

    def skill(self, name='demo', description=DESC, **files):
        self.file(name + '/SKILL.md', '---\nname: demo\ndescription: %s\n---\n本文\n' % description)
        return self.folder/name

    def test_shared_files_are_the_same_in_both_versions(self):
        for rel in ('scripts/validate_skill.py', 'assets/templates/node-contract.md', 'references/loop-engineering.md',
                    'references/graph-engineering.md', 'references/state-and-progress.md', 'references/data-contracts.md',
                    'references/file-splitting.md'):
            a, b = ((d/rel).read_text(encoding='utf-8') for d in (ARCHITECT, DESKTOP_ARCHITECT))
            self.assertEqual(a, b, rel)

    def test_mostly_failed_runs_are_not_a_pass(self):
        # 3回のうち2回が利用上限などで判定不能でも「合格」になっていた
        case = {'id': 1, 'prompt': 'x', 'should_trigger': True}
        ok, dead = {'demo'}, None
        for results, status in (([ok, dead, dead], 'error'), ([ok, ok, dead], 'pass'), ([dead] * 3, 'error')):
            self.assertEqual(trigger_eval.summarize_case(case, results, 'demo')['status'], status)

    def test_platform_limits_for_all_targets(self):
        check = DESKTOP_ARCHITECT/'scripts/check_platform.py'
        d = self.skill()
        self.assertEqual(run_py(check, d, '--target', 'all').returncode, 0)
        self.file('demo/scripts/a.ts', 'x')
        self.assertEqual(run_py(check, d, '--target', 'claude-ai', 'm365').returncode, 0)
        r = run_py(check, d, '--target', 'gemini')
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('scripts/a.ts は受け付けない拡張子', r.stdout)
        self.file('demo/scripts/net.py', 'import urllib' + '.request\n')
        self.assertIn('実行時に通信できない', run_py(check, d, '--target', 'chatgpt').stdout)
        self.assertNotIn('実行時に通信できない', run_py(check, d, '--target', 'claude-ai').stdout)

    def test_desktop_zip_shapes_and_output_folder(self):
        pack = DESKTOP_ARCHITECT/'scripts/pack_desktop_skill.py'
        d = self.skill()
        self.file('demo/LICENSE', 'x')
        self.file('demo/scripts/a.mjs', 'x')
        r = run_py(pack, '.', '--target', 'all', cwd=d)      # スキルのフォルダの中に作ると、zip が次の zip に入る
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertEqual(run_py(pack, d, '--target', 'all', '-o', self.folder/'out').returncode, 0)
        names = {t: sorted(zipfile.ZipFile(self.folder/'out'/('demo-%s.zip' % t)).namelist()) for t in ('claude-ai', 'm365', 'gemini', 'chatgpt')}
        self.assertEqual(names['m365'], ['LICENSE.txt', 'SKILL.md', 'scripts/a.mjs'])
        self.assertEqual(names['gemini'], ['LICENSE.txt', 'SKILL.md'])
        self.assertEqual(names['claude-ai'], ['demo/LICENSE', 'demo/SKILL.md', 'demo/scripts/a.mjs'])
        self.assertEqual(names['chatgpt'], names['claude-ai'])


@unittest.skipUnless(HAS_OPENPYXL, 'openpyxl が無い')
class StaticTriageTests(TemporaryCase):
    """申請書の読み出し → クラスタ化 → 判定 → 検査 → 書き戻しを通しで回す。"""
    HEADER = ['No.', 'ルールID', 'ファイル名', '指摘内容', '行番号', '該当コード', '判定', '分類コード', '根拠', '代替措置']
    ROWS = [
        [1, 'A5-1-1', 'src/motor.cpp', "Literal '100' used", 10, 'x = 100;'],
        [2, 'A5-1-1', 'src/motor.cpp', "Literal '200' used", 20, 'y = 200;'],
        [3, 'A5-1-1', 'src/vendor/lib.cpp', "Literal '300' used", 30, 'z = 300;'],
        [4, 'M0-1-9', 'src/io.cpp', 'Dead code', 40, 'return;'],
    ]

    def setUp(self):
        super().setUp()
        self.book = self.make_book()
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
        self.out = self.folder/'out'

    def make_book(self, rows=None, name='申請書.xlsx', edit=None):
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = '指摘一覧'
        ws['A1'] = '誤検知・逸脱申請書'
        for r, row in enumerate([self.HEADER] + (self.ROWS if rows is None else rows), 3):
            for c, v in enumerate(row, 1):
                ws.cell(row=r, column=c, value=v)
        wb.create_sheet('表紙')['B2'] = '提出用'
        if edit:
            edit(wb, ws)
        wb.save(self.folder/name)
        return self.folder/name

    def run_script(self, name, *args):
        """同じプロセスの中で動かす。openpyxl の読み込みを毎回やり直さないため。"""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = Lazy(f'static-analysis-triage/scripts/{name}').main([str(a) for a in args])
            except SystemExit as stop:
                code = stop.code
        return subprocess.CompletedProcess(name, code, out.getvalue(), err.getvalue())

    def run_ok(self, name, *args):
        r = self.run_script(name, *args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def saved(self, name, data):
        return self.file(name, json.dumps(data, ensure_ascii=False))

    def clusters(self, work='work'):
        """T1 と T2。work を変えると、別の回の仕分けになる。"""
        findings, out = self.folder/work/'findings.json', self.folder/work/'clusters.json'
        self.log = self.run_ok('read_findings.py', '--form-spec', self.saved('work/form-spec.json', self.spec), '-o', findings)
        self.log += self.run_ok('cluster_findings.py', '--findings', findings, '--scope',
                                self.saved('work/triage-scope.json', self.scope), '-o', out)
        return out, json.loads(out.read_text(encoding='utf-8'))

    def judge(self, data, out=None):
        for c in data['clusters']:
            c.update(uniformity='uniform', status='done')
            if c['external']:
                c.update(verdict='deviate', code='DV-EXT', rationale='外部提供コードで変更できないため逸脱とする',
                         alternative='提供元に報告し、結合試験で該当箇所の動作を確認する')
            else:
                c.update(verdict='fix', code=None, rationale=f"{c['rule_id']} に合わせて書き換えて修正する", alternative=None)
        if out:
            self.write(out, data)

    @staticmethod
    def write(path, data):
        path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')

    def judged(self, work='work'):
        out, data = self.clusters(work)
        self.judge(data, out)
        return out, data

    def write_forms(self, clusters, *args):
        return self.run_script('write_forms.py', '--clusters', clusters, '--form-spec',
                               self.saved('work/form-spec.json', self.spec), '--out-dir', self.out, *args)

    def rows_of(self, path, sheet='指摘一覧', first=4):
        import openpyxl
        ws = openpyxl.load_workbook(path)[sheet]
        return [[c.value for c in row] for row in ws.iter_rows(min_row=first) if any(c.value is not None for c in row)]

    def test_whole_flow_writes_copy_and_deviation_record(self):
        out, data = self.clusters()
        sizes = sorted(c['member_count'] for c in data['clusters'])
        self.assertEqual(sizes, [1, 1, 2])  # 数値だけ違う2件は束ねられ、外部コードは別クラスタ
        self.assertEqual(self.run_script('check_triage.py', out).returncode, 1)  # 未判定のまま
        r = self.write_forms(out)
        self.assertEqual((r.returncode, self.out.exists()), (1, False), r.stdout + r.stderr)  # 検査に通るまで書かない
        self.judge(data, out)
        self.assertIn('逸脱のルール別: A5-1-1 1', self.run_ok('check_triage.py', out))
        before = self.book.read_bytes()
        r = self.write_forms(out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.book.read_bytes(), before)  # 原本は書き換えない
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ['申請書.xlsx', '逸脱記録書.xlsx'])
        rows = self.rows_of(self.out/'申請書.xlsx')
        self.assertEqual([row[6] for row in rows], ['修正', '修正', '逸脱', '修正'])
        self.assertEqual((rows[2][7], rows[0][3]), ('DV-EXT', "Literal '100' used"))
        record = self.rows_of(self.out/'逸脱記録書.xlsx', '逸脱記録', 2)
        self.assertEqual(len(record), 1)
        self.assertEqual(record[0][:5] + record[0][7:], [1, 'A5-1-1', 'src/vendor/lib.cpp', 30, 'DV-EXT', "Literal '300' used"])

    def test_writing_into_finding_column_stops_without_output(self):
        out, _ = self.judged()
        self.spec['application_form']['columns']['rationale'] = '指摘内容'
        r = self.write_forms(out)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('重なっている', r.stderr)
        self.assertEqual(list(self.out.iterdir()), [])
        self.spec['application_form']['columns']['rationale'] = '根きょ'
        r = self.write_forms(out)
        self.assertEqual((r.returncode, list(self.out.iterdir())), (1, []), r.stdout + r.stderr)
        self.assertIn("'根きょ'", r.stderr)

    def test_deviate_without_alternative_fails_check(self):
        out, data = self.judged()
        for c in data['clusters']:
            if c['external']:
                c['alternative'] = ''
        self.write(out, data)
        r = self.run_script('check_triage.py', out)
        self.assertEqual(r.returncode, 1)
        self.assertIn('代替措置', r.stdout + r.stderr)

    def test_judgments_go_to_their_own_rows_after_the_book_is_edited(self):
        for ids in (True, False):
            self.spec['source']['id_column'] = 'No.' if ids else None
            self.make_book()
            out, _ = self.judged(f'work-{ids}')
            blank = [[None]*10]
            for label, rows in (('そのまま', self.ROWS), ('並べ替え', self.ROWS[::-1]), ('行の挿入', blank + self.ROWS)):
                with self.subTest(label, 通番=ids):
                    self.make_book(rows)
                    r = self.write_forms(out)
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                    for row in self.rows_of(self.out/'申請書.xlsx'):
                        self.assertEqual((row[6], row[1] in row[8]), ('逸脱' if 'vendor' in row[2] else '修正', 'vendor' not in row[2]))
                    self.assertEqual('位置が変わっていた' in r.stdout, label != 'そのまま')
            kept = (self.out/'申請書.xlsx').read_bytes()
            broken = {'1件消えた': self.ROWS[1:], '指摘が増えた': self.ROWS + [[5, 'A7-1-1', 'src/a.cpp', 'x', 1, 'y']],
                      '行番号が変わった': [self.ROWS[0][:4] + [11, 'x = 100;']] + self.ROWS[1:]}
            if ids:
                broken['通番を振り直した'] = [[9 - row[0]] + row[1:] for row in self.ROWS]
            for label, rows in broken.items():
                with self.subTest(label, 通番=ids):
                    self.make_book(rows)
                    r = self.write_forms(out)
                    self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                    self.assertIn('T1 からやり直す', r.stderr)
                    self.assertEqual((self.out/'申請書.xlsx').read_bytes(), kept)  # 前回の生成物に触れない

    def test_only_the_same_problem_is_put_together(self):
        cluster = Lazy('static-analysis-triage/scripts/cluster_findings.py')
        for same, a, b in ((False, '(volatile uint32_t*)0x40020000', '(volatile uint32_t*)p'), (False, 'buf[10]', 'buf[i]'),
                           (False, 'f("abc")', 'f(x)'), (False, "c == 'a'", 'c == e'), (False, 'malloc(4)', 'foo(4)'),
                           (False, '(uint16)x', '(uint32)x'), (True, '100U', '200U'), (True, '1.25F', '.5F'),
                           (True, "10'000U", '5U'), (True, '(volatile uint32_t *)p', '(volatile uint32_t*)q'),
                           (True, 'x = 100;  // 速度', 'y=200;'), (True, 'return value_0;', 'return value_1;')):
            with self.subTest(f'{a} / {b}'):
                self.assertEqual(cluster.normalize_code(a) == cluster.normalize_code(b), same)
        for same, a, b in ((False, "Conversion from 'int32_t' to 'uint8_t'", "Conversion from 'uint8_t' to 'int32_t'"),
                           (False, "Banned function 'memcpy'", "Banned function 'strcpy'"),
                           (True, "It isn't checked before 'p_motor'", "It isn't checked before 'q'"),
                           (True, '変数「speed」は未使用', '変数「rpm」は未使用')):
            with self.subTest(f'{a} / {b}'):
                self.assertEqual(cluster.normalize_message(a) == cluster.normalize_message(b), same)
        for want, message in (('individual', "The value assigned to 'ptr' is never used"), ('individual', "Using a moved-from object 'buf'"),
                              ('individual', "Object 'x' is used after its lifetime has ended in constructor"),
                              ('individual', 'Unsigned integer operation may wrap around'), ('individual', 'ヌルポインタを参照外しする可能性'),
                              ('uniform', 'Missing brace'), ('uniform', 'C-style cast used'), ('uniform', 'Cスタイルのキャストが使われている'),
                              ('unknown', "Variable 'default_speed' is suspicious"), ('unknown', 'Buffer index uses a magic number')):
            with self.subTest(message):
                self.assertEqual(cluster.guess_uniformity({'message': message}), want)
        for want, path in ((True, 'src/vendor/a.cpp'), (True, r'C:\work\src\vendor\a.cpp'), (True, './src/vendor/a.cpp'),
                           (False, 'src/vendor_adapter/a.cpp'), (False, 'mysrc/vendor/a.cpp')):
            with self.subTest(path):
                self.assertEqual(cluster.under(path, 'src/vendor'), want)
        self.scope['external_paths'].append('src/generated/')
        self.clusters()
        self.assertIn("'src/generated/' に当たる指摘が無い", self.log)
        self.assertNotIn("'src/vendor/' に当たる", self.log)

    def test_rebuilding_clusters_keeps_the_judgments(self):
        out, data = self.clusters()
        first, external, dead = data['clusters'][0], *(next(c for c in data['clusters'] if t(c)) for t in (
            lambda c: c['external'], lambda c: c['rule_id'] == 'M0-1-9'))
        first.update(uniformity='individual', uniformity_source='manual')
        first['members'][1].update(verdict='fix', rationale='名前付き定数に置き換えて修正する')
        external.update(uniformity='uniform', status='done', verdict='deferred', rationale='提供元に確認できていないため保留')
        dead.update(uniformity='uniform', status='done', verdict='fix', rationale='到達しない文を削除して修正する')
        self.write(out, data)
        self.make_book([self.ROWS[2], self.ROWS[1], self.ROWS[0]])     # 並べ替え、M0-1-9 の指摘は無くなった
        _, again = self.clusters()
        got = dict((c['rule_id'] + str(c['external']), c) for c in again['clusters'])
        self.assertEqual([c['status'] for c in (got['A5-1-1False'], got['A5-1-1True'])], ['pending', 'done'])
        self.assertEqual([(m['id'], m.get('verdict')) for m in got['A5-1-1False']['members']], [('2', 'fix'), ('1', None)])
        self.assertRegex(self.log, r'引き継いだ判定: クラスタ \d 個、1件ずつ判定したもの \d 件')
        self.assertRegex(self.log, r'引き継がなかった判定: 1 件（M0-1-9')
        self.assertEqual(json.loads((out.parent/'clusters.json.bak').read_text(encoding='utf-8')), data)
        kept = out.read_bytes()                      # 別の申請書の仕分けで上書きしない
        self.spec['source']['workbook'] = str(self.make_book(name='別の申請書.xlsx'))
        findings = self.folder/'work/findings.json'
        self.run_ok('read_findings.py', '--form-spec', self.saved('work/form-spec.json', self.spec), '-o', findings)
        r = self.run_script('cluster_findings.py', '--findings', findings, '--scope', self.folder/'work/triage-scope.json', '-o', out)
        self.assertEqual((r.returncode, out.read_bytes()), (1, kept), r.stdout + r.stderr)

    def save_decisions(self, out):
        return self.run_ok('cluster_findings.py', '--clusters', out, '--scope', self.folder/'work/triage-scope.json', '--save-decisions')

    def test_saved_decision_is_reapplied_until_it_is_withdrawn(self):
        out, data = self.judged()
        dead = next(c for c in data['clusters'] if c['rule_id'] == 'M0-1-9')
        dead.update(verdict='false_positive', code='FP-MACRO', rationale='他のビルド構成では使う文のため（FP-MACRO）')
        self.write(out, data)
        self.save_decisions(out)
        db = Path(self.scope['decisions_db'])
        first = json.loads(db.read_text(encoding='utf-8'))
        self.assertEqual(first['decisions'][dead['cluster_id']]['tool_version'], '2024.2')

        self.scope['tools'][0]['version'] = '2025.1'
        out, again = self.clusters('次の回')
        by_id = dict((c['cluster_id'], c) for c in again['clusters'])
        self.assertEqual([c['auto_applied'] for c in again['clusters'] if c['rule_id'] == 'A5-1-1'], [True, True])
        self.assertIn('Helix QAC 2024.2 → 2025.1', self.log)
        self.assertEqual((by_id[dead['cluster_id']]['verdict'], by_id[dead['cluster_id']]['previous_decision']['code']), (None, 'FP-MACRO'))
        by_id[dead['cluster_id']].update(uniformity='uniform', status='done', verdict='deferred', rationale='ビルド構成の一覧が無く確かめられない')
        self.write(out, again)
        self.run_ok('check_triage.py', out)          # 再適用した判定は、そのまま検査に通る
        self.assertIn('変更なし: 2 件 / 取り消し: 1 件', self.save_decisions(out))
        second = json.loads(db.read_text(encoding='utf-8'))['decisions']
        self.assertNotIn(dead['cluster_id'], second)
        for key, value in second.items():
            self.assertEqual(value, first['decisions'][key])   # いつ・どの版で決めたかを書き換えない

    def test_context_dependent_or_outdated_decision_is_only_a_hint(self):
        self.make_book([[1, 'X1', 'src/a.cpp', 'Suspicious call', 1, 'f(1);']])
        out, data = self.clusters()
        data['clusters'][0].update(uniformity='uniform', status='done', verdict='false_positive', code='FP-RANGE',
                                   rationale='呼び出し元が範囲を保証しているため（FP-RANGE）')
        self.write(out, data)
        self.save_decisions(out)
        _, again = self.clusters('次の回')
        c = again['clusters'][0]
        self.assertEqual((c['verdict'], c['status'], c['previous_decision']['code']), (None, 'pending', 'FP-RANGE'))
        db = Path(self.scope['decisions_db'])
        old = json.loads(db.read_text(encoding='utf-8'))
        del old['fingerprint_version']
        self.write(db, old)
        _, third = self.clusters('その次の回')
        self.assertIsNone(third['clusters'][0]['previous_decision'])
        self.assertIn('版が違う', self.log)
        self.judge(third, self.folder/'その次の回/clusters.json')
        self.save_decisions(self.folder/'その次の回/clusters.json')
        self.assertEqual(json.loads((db.parent/'decisions.json.v1').read_text(encoding='utf-8')), old)

    def test_dropped_findings_are_reported(self):
        def edit(wb, ws):
            ws.merge_cells('B4:B5')                  # ルールIDの欄を縦に結合した様式。2件目も同じルールとして読む
            ws['B7'] = None
        self.make_book(edit=edit)
        out, data = self.clusters()
        self.assertIn('取り込み: 3 件', self.log)
        self.assertIn('7 行目（rule_id）', self.log)
        self.assertEqual(data['clusters'][0]['member_count'], 2)
        self.judge(data, out)
        self.assertIn('7 行目', self.run_ok('check_triage.py', out))
        first, second = data['clusters']
        gone = first['members'].pop()
        self.write(out, data)
        r = self.run_script('check_triage.py', out)
        self.assertEqual(r.returncode, 1)
        self.assertIn('どのクラスタにも入っていない指摘がある: 申請書の 5 行目', r.stdout)
        first['members'].append(gone)
        second['members'].append(gone)
        self.write(out, data)
        self.assertIn('2つのクラスタに入っている', self.run_script('check_triage.py', out).stdout)

    def test_filled_cells_stop_the_writing(self):
        out, data = self.judged()
        self.make_book(edit=lambda wb, ws: ws.__setitem__('G5', '誤検知'))
        r = self.write_forms(out)
        self.assertEqual((r.returncode, list(self.out.iterdir())), (1, []), r.stdout + r.stderr)
        self.assertIn("G 列に '誤検知': 5 行目", r.stderr)
        self.assertEqual(self.write_forms(out, '--overwrite').returncode, 0)
        self.assertEqual(self.rows_of(self.out/'申請書.xlsx')[1][6], '修正')

        import openpyxl
        template = openpyxl.Workbook()
        ws = template.active
        ws.title = '逸脱記録'
        for c, name in enumerate(self.spec['deviation_record']['columns'].values(), 1):
            ws.cell(1, c, name)
        ws['F2'] = '承認者'
        template.save(self.folder/'記録書.xlsx')
        self.make_book()
        kept = (self.out/'申請書.xlsx').read_bytes()
        self.spec['deviation_record']['template'] = str(self.folder/'記録書.xlsx')
        r = self.write_forms(out, '--overwrite')     # 承認欄は --overwrite でも潰さない。申請書だけ先に出すこともしない
        self.assertEqual((r.returncode, (self.out/'申請書.xlsx').read_bytes()), (1, kept), r.stdout + r.stderr)
        self.assertIn("'承認者'", r.stderr)

        self.make_book(edit=lambda wb, ws: ws.merge_cells('I4:I6'))
        r = self.write_forms(out)
        self.assertEqual(r.returncode, 1)
        self.assertIn('結合', r.stderr)

    def test_array_formula_and_missing_dimension(self):
        from openpyxl.worksheet.formula import ArrayFormula
        out, _ = self.judged()
        self.make_book(edit=lambda wb, ws: wb['表紙'].__setitem__('C3', ArrayFormula('C3:C4', '=SUM(指摘一覧!A4:A7)')))
        r = self.write_forms(out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for label, dimension in (('無い', b''), ('狭い', b'<dimension ref="A1:J4"/>')):
            with self.subTest(label):
                src, dest = self.make_book(), self.folder/'寸法.xlsx'
                with zipfile.ZipFile(src) as a, zipfile.ZipFile(dest, 'w') as b:
                    for n in a.namelist():
                        b.writestr(n, re.sub(rb'<dimension [^>]*/>', dimension, a.read(n)))
                self.assertIn('値のある行 6（最後は 7 行目）/ 列数 10', self.run_ok('read_findings.py', '--inspect', dest))
                self.spec['source']['workbook'] = str(dest)
                _, data = self.clusters(f'寸法-{label}')
                self.assertEqual(sum(c['member_count'] for c in data['clusters']), 4)

    def test_record_sheet_in_the_same_workbook(self):
        def edit(wb, ws):
            record = wb.create_sheet('逸脱記録')
            for c, name in enumerate(self.spec['deviation_record']['columns'].values(), 1):
                record.cell(1, c, name)
        self.make_book(edit=edit)
        self.spec['deviation_record']['template'] = str(self.book)
        out, data = self.judged()
        next(c for c in data['clusters'] if c['rule_id'] == 'M0-1-9')['rationale'] = '= default の宣言に置き換えて修正する'
        self.write(out, data)
        r = self.write_forms(out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([row[6] for row in self.rows_of(self.out/'申請書.xlsx')], ['修正', '修正', '逸脱', '修正'])
        self.assertEqual(len(self.rows_of(self.out/'申請書.xlsx', '逸脱記録', 2)), 1)
        import openpyxl
        cell = openpyxl.load_workbook(self.out/'申請書.xlsx')['指摘一覧']['I7']
        self.assertEqual((cell.data_type, cell.value[:9]), ('s', '= default'))

        self.spec['deviation_record']['template'] = None        # 逸脱が無くなっても残る前回の記録書を知らせる
        self.assertEqual(self.write_forms(out).returncode, 0)
        for c in data['clusters']:
            c.update(verdict='fix', code=None, alternative=None)
        self.write(out, data)
        self.assertIn('前回の逸脱記録書が残っている', self.write_forms(out).stdout)

    def test_shapes_that_will_be_lost_are_reported(self):
        src, dest = self.make_book(), self.folder/'図形.xlsx'
        with zipfile.ZipFile(src) as a, zipfile.ZipFile(dest, 'w') as b:
            for n in a.namelist():
                b.writestr(n, a.read(n))
            b.writestr('xl/drawings/drawing1.xml', '<xdr:wsDr xmlns:xdr="x"><xdr:sp macro=""></xdr:sp><xdr:pic></xdr:pic></xdr:wsDr>')
        self.spec['source']['workbook'] = str(dest)
        self.assertIn('図形・線・テキストボックスが 1 個ある', self.run_ok('read_findings.py', '--inspect', dest))
        out, _ = self.judged()
        self.assertIn('テキストボックス 1 個', self.write_forms(out).stdout)


class NotionMdTests(TemporaryCase):
    """notion_md.py: 節への追記・タイトルでの探す/作る・選択肢の検査（API はモック）。"""
    SCHEMA = {'名前': {'type': 'title'}, '種別': {'type': 'select', 'select': {'options': [{'name': '日記'}, {'name': 'リサーチ'}]}},
              '日付': {'type': 'date'}, '要約': {'type': 'rich_text'}}
    PAGE = '# x\n\n## 体調\n- 睡眠:\n- 調子:\n\n## 今日の学び\n-\n\n## 雑記\n'

    TRUNCATED = False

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
                return {'markdown': self.PAGE, 'truncated': self.TRUNCATED, 'unknown_block_ids': []}
            if method == 'GET' and path == '/v1/pages/p1':
                return {'properties': {'名前': {'type': 'title', 'title': [{'plain_text': '題'}]}, 'URL': {'type': 'url', 'url': 'https://x.y'},
                                       '件数': {'type': 'number', 'number': None}, '済': {'type': 'checkbox', 'checkbox': True}}}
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

    def append(self, page, *sections):
        """(節, 行) を足す。送った編集を順に当てた後のページを self.PAGE にして、終了コードと表示を返す。"""
        self.PAGE = page
        request, calls = self.fake()
        code, out = self.run_md(['append', '--page-id', 'p1'] + [x for name, line in sections for x in ('--section', name, '--line', line)], request)
        for body in [c[2] for c in calls if c[0] == 'PATCH']:
            for u in (body.get('update_content') or {}).get('content_updates', []):
                self.assertEqual(self.PAGE.count(u['old_str']), 1, u)
                self.PAGE = self.PAGE.replace(u['old_str'], u['new_str'])
            if 'insert_content' in body:
                self.PAGE += '\n' + body['insert_content']['content']
        return code, out

    def test_append_goes_under_the_section_not_into_code_or_subsection(self):
        cases = [
            ('## メモ\n```\n# 設定\n- url:\n```\n- a\n### 詳細\n- b\n\n## 次\n', '- url: x',
             '## メモ\n```\n# 設定\n- url:\n```\n- a\n- url: x\n### 詳細\n- b\n\n## 次\n'),
            ('```\n## メモ\n```\n\n## メモ\n- a\n', '- c', '```\n## メモ\n```\n\n## メモ\n- a\n- c\n'),
        ]
        for page, line, expected in cases:
            with self.subTest(page=page):
                self.assertEqual(self.append(page, ('メモ', line))[0], 0)
                self.assertEqual(self.PAGE, expected)

    def test_append_to_parent_and_child_in_one_call(self):
        for order in ([('親', '- x'), ('子', '- y')], [('子', '- y'), ('親', '- x')]):
            with self.subTest(order=order):
                self.assertEqual(self.append('## 親\n- a\n### 子\n- b\n\n## 次\n', *order)[0], 0)
                self.assertEqual(self.PAGE, '## 親\n- a\n- x\n### 子\n- b\n- y\n\n## 次\n')

    def test_repeated_append_is_skipped_even_when_notion_escapes_the_text(self):
        page = '## a\\_b\n- 単価は \\$5\n- 気づき\n'
        code, out = self.append(page, ('a_b', '- 単価は $5'), ('a_b', '気づき'))
        self.assertEqual((code, self.PAGE, out.count('SKIP')), (0, page, 2), out)

    def test_append_stops_without_writing_when_the_place_is_uncertain(self):
        page = '## メモ\n- a\n\n## メモ\n- b\n'
        self.assertEqual((self.append(page, ('メモ', '- c'))[0], self.PAGE), (2, page))
        self.TRUNCATED = True
        for name in ('メモ', '無い節'):
            self.assertEqual((self.append('## メモ\n- a\n', (name, '- c'))[0], self.PAGE), (2, '## メモ\n- a\n'))

    def test_read_props_prints_values_before_the_body(self):
        self.PAGE = '本文\n'
        code, out = self.run_md(['read', '--page-id', 'p1', '--props'], self.fake()[0])
        self.assertEqual((code, out), (0, '名前=題\nURL=https://x.y\n件数=\n済=true\n\n本文\n'))

    def test_create_with_unknown_result_exits_3(self):
        import urllib.error
        body = str(self.file('b.md', '本文'))
        lost = [ConnectionResetError('切断'), TimeoutError('時間切れ'), http.client.IncompleteRead(b''),
                urllib.error.HTTPError('u', 502, 'bad', {}, io.BytesIO(b'{}'))]
        refused = urllib.error.HTTPError('u', 400, 'bad', {}, io.BytesIO(b'{}'))
        for error, expected in [(e, 3) for e in lost] + [(refused, 1)]:
            def urlopen(req, timeout=None, error=error):
                if req.get_method() == 'POST':
                    raise error
                return io.BytesIO(json.dumps({'properties': self.SCHEMA}).encode())
            err = io.StringIO()
            with self.subTest(error=repr(error)), patch('urllib.request.urlopen', urlopen), \
                    patch.dict(os.environ, {'NOTION_TOKEN': 'x'}), contextlib.redirect_stderr(err), \
                    patch.object(sys, 'argv', ['notion_md.py', 'create', '--data-source-id', 'ds', '--title', 't', '--file', body]):
                with self.assertRaises(SystemExit) as cm:
                    notion_md.main()
                self.assertEqual(cm.exception.code, expected)
                self.assertEqual('作成結果が不明' in err.getvalue(), expected == 3)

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

    def test_code_in_angle_brackets_is_searchable(self):
        bodies = {self.A: '<callout icon="x">要約</callout>\nstd::vector<uint8_t> buf;\n#include <cstdint>\n'}
        request, _ = self.fake([self.page(self.A, 'a', '2026-12-01T00:00:00.000Z')], bodies)
        for word in ('cstdint', 'uint8_t'):
            code, out = self.run_grep([word], request)
            self.assertIn(self.A, out)
        self.assertIn('std::vector<uint8_t> buf;', out)
        self.assertEqual(self.run_grep(['callout', '--no-sync'], request)[1].strip(), '該当なし')

    def test_where_on_select_is_an_exact_match(self):
        bodies = {self.A: '語\n', self.B: '語\n'}
        request, _ = self.fake([self.page(self.A, 'a', '2026-12-01T00:00:00.000Z', kind='EA'),
                                self.page(self.B, 'b', '2026-12-01T00:00:00.000Z', kind='EA開発')], bodies)
        code, out = self.run_grep(['語', '--where', '種別=EA'], request)
        self.assertIn(self.A, out)
        self.assertNotIn(self.B, out)

    def test_one_unreadable_page_does_not_stop_the_search(self):
        old = '2026-11-01T00:00:00.000Z'
        pages = [self.page(self.A, 'a', old), self.page(self.B, 'b', old)]
        bodies = {self.A: 'A の語\n', self.B: 'B の語\n'}
        good, calls = self.fake(pages, bodies)

        def broken(method, path, payload=None):
            if '/markdown' in path and self.B in path:
                raise SystemExit(1)
            return good(method, path, payload)
        code, out = self.run_grep(['語'], broken)
        self.assertEqual(code, 0, out)
        self.assertIn(self.A, out)
        self.assertNotIn(self.B, out)
        calls.clear()
        self.assertIn(self.B, self.run_grep(['語'], good)[1])
        self.assertEqual(len(self.reads(calls)), 1)  # 読めなかったページだけ読み直す
        many = [self.page('%d' % i * 8 + '-1111-1111-1111-111111111111', str(i), old) for i in range(3, 7)]

        def all_broken(method, path, payload=None):
            if '/markdown' in path:
                raise SystemExit(1)
            return self.fake(many, {})[0](method, path, payload)
        self.assertEqual(self.run_grep(['語'], all_broken)[0], 1)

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
        reveal = Lazy('reveal-file/scripts/reveal.py')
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

    def test_editor_uses_insiders_when_code_is_missing(self):
        reveal = Lazy('reveal-file/scripts/reveal.py')
        a = self.file('a.pdf', 'x')
        found = {'code-insiders': 'C:/bin/code-insiders.cmd'}
        for table, rc, word in ((found, 0, 'code-insiders'), ({}, 3, 'PATH に無い')):
            out = io.StringIO()
            with patch.object(reveal.shutil, 'which', table.get), patch.object(reveal, 'is_remote_shell', return_value=False), \
                    contextlib.redirect_stdout(out):
                self.assertEqual(reveal.main(['--dry-run', '--editor', str(a)]), rc)
            self.assertIn(word, out.getvalue())


class CppScriptTests(TemporaryCase):
    def run_script(self, rel, *args):
        return run_py(ROOT/'skills'/rel, *args)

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


class NextDesignTests(TemporaryCase):
    DIR = ROOT/'skills/nextdesign-cpp14-implementation'
    DOC = '/** @brief x\n * @sideeffect なし\n * @pre なし */\n'
    BOOL = '/** @brief x\n * @retval true 済\n * @retval false 範囲外\n * @sideeffect なし\n * @pre なし */\n'

    def doxygen(self, text, code, *messages):
        r = run_py(self.DIR/'scripts/validate_doxygen.py', self.file('a.h', text))
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        for message in messages:
            self.assertIn(message, r.stdout)

    def test_doxygen_reports_what_the_next_step_would_reject(self):
        # 関数を読み飛ばす・タグの有無だけを見る、で「合格」にしていた
        wrap = 'class Foo {\npublic:\n%s\n};\n'
        for body, message in [
                ('/** 速度 */ bool SetSpeed(int rpm);', '@brief がない'), ('bool F();  /**< 末尾 */', 'Doxygen コメントがない'),
                ('/* メモ */ bool F();', 'Doxygen コメントがない'), ('struct Bar Get();', 'Doxygen コメントがない'),
                ('enum Mode GetMode();', 'Doxygen コメントがない'), ('template <typename T> void F(T a);', 'Doxygen コメントがない'),
                ('bool operator==(const Foo& o) const;', 'Doxygen コメントがない'),
                ('void F() __attribute__((weak));', 'Doxygen コメントがない'),
                (self.BOOL.replace('true 済', 'true') + 'bool F();', '成立条件がない'),
                (self.BOOL.replace(' * @retval false 範囲外\n', '') + 'bool F();', '@retval false がない'),
                (self.DOC.replace('なし\n * @pre', '\n * @pre') + 'void F();', '@sideeffect が空'),
                (self.DOC.replace('@brief x', '@brief <何をするか>') + 'void F();', '記入欄'),
                (self.DOC + 'void F(int);', '名前がない'), (self.DOC.replace('x\n', 'x\n * @param[in] a 値\n') + 'void F();', '存在しない引数')]:
            with self.subTest(body=body):
                self.doxygen(wrap % body, 1, message)
        self.doxygen('class Foo {\npublic: bool F();\n};\n', 1, 'Doxygen コメントがない')
        self.doxygen('constexpr int kA = 1;\n', 1, '関数を1つも読めなかった')

    def test_doxygen_does_not_reject_valid_code(self):
        wrap = 'class Foo {\npublic:\n' + self.DOC + 'void F();\n%s\n};\n'
        for body in ['static constexpr std::uint32_t kMask = (1U << 3);', 'Bar foo_ = Bar(1);', 'void (*cb_)(int);',
                     'Foo() = default;\nFoo(const Foo&) = delete;\nFoo& operator=(const Foo&) = delete;',
                     '/// @brief x\n/// @sideeffect なし\n/// @pre なし\nvoid G() { T y = Clamp(x); if (a) { H(); } }',
                     '/** @brief 速度。 @return 速度 [rpm] @sideeffect なし @pre なし */\nint G() const;',
                     self.DOC.replace('x\n', 'x\n * @param[in] cb 通知先\n') + 'void G(void (*cb)(int));',
                     self.DOC.replace('x\n', 'x\n * @param[in] a 値\n') + 'explicit Foo(int a) : a_{a}, b_(a) {}\nint a_;']:
            with self.subTest(body=body):
                self.doxygen(wrap % body, 0, 'WARN 0 件')
        self.doxygen('#define X(a) \\\n  int a(); \\\n  int b();\n' + wrap % '' + 'inline void Foo::F() {}\nstatic const Bar kBar(1, 2);\n', 0)
        self.doxygen(wrap % 'void (*GetHandler(int a))(int);', 0, 'SKIP   ')
        self.doxygen(wrap.replace(' * @pre なし */', ' */') % '', 0, '@pre がない')

    def test_documented_examples_pass(self):
        template = (self.DIR/'assets/templates/header-template.h').read_text(encoding='utf-8')
        filled = re.sub(r'<(\w+)>', r'\1', template)            # <ClassName> などの名前
        self.doxygen(filled, 1, '記入欄が残っている')
        self.doxygen(re.sub(r'<[^<>\n]*[ぁ-んァ-ヶ一-龠][^<>\n]*>', '説明', filled), 0, 'WARN 0 件')
        design = (self.DIR/'references/function-design.md').read_text(encoding='utf-8')
        self.doxygen('class A {\npublic:\n' + re.search(r'```cpp\n(/\*\*.*?)```', design, re.DOTALL)[1] + '};\n', 0, 'WARN 0 件')

    def trace(self, classes, header, code, *messages, questions=()):
        index = self.file('i.json', json.dumps({'source': 'x', 'classes': classes, 'open_questions': list(questions)}))
        self.file('inc/a.h', header)
        r = run_py(self.DIR/'scripts/check_traceability.py', '--index', index, '--sources', self.folder/'inc')
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        for message in messages:
            self.assertIn(message, r.stdout)

    @staticmethod
    def fn(name, *params, ret='void', **extra):
        return {'id': name, 'name': name, 'return_type': ret, 'visibility': 'public',
                'parameters': [{'type': t, 'name': n} for t, n in params], **extra}

    def test_declarations_are_compared_by_class_and_type(self):
        fn = self.fn
        motor = {'name': 'Motor', 'functions': [fn('Init', ret='bool'), fn('Set', ('std::int32_t', 'speed'), ret='bool')]}
        good = 'class Motor {\npublic:\n  bool Init();\n  bool Set(std::int32_t speed);\n};\n'
        for name, header, code, message in [
                ('そろっている', good, 0, '合格'),
                ('コメントとマクロにだけある', '#define R Init()\n' + good.replace('bool Init', '// bool Init'), 1, 'Init: 設計にあるが'),
                ('別のクラスにだけある', 'class Pump { public: bool Init(); };\n' + good.replace('bool Init();', ''), 1, 'Init: 設計にあるが'),
                ('引数の型が違う', good.replace('int32_t', 'uint32_t'), 1, '引数が設計と違う'),
                ('戻り値の型が違う', good.replace('bool Init', 'void Init'), 1, '戻り値の型が設計と違う'),
                ('設計に無い public', good.replace('bool Init();', 'bool Init(); void Extra();'), 1, '設計に無い public 関数'),
                ('設計に無い private', good.replace('};', 'private:\n  void Helper();\n};'), 0, '設計に無い private 関数'),
                ('クラスの指定なし', good.replace('class Motor', 'class Engine'), 1, 'クラスの定義が見つからない'),
                ('コンストラクタと default は数えない', good.replace('bool Init();', 'bool Init(); explicit Motor(int a); ~Motor() = default;'), 0, 'WARN 0 件')]:
            with self.subTest(name=name):
                self.trace([motor], header, code, message)
        self.trace([motor], good, 1, '未解決のまま', questions=[{'where': 'Motor', 'question': '範囲'}])
        overload = {'name': 'Motor', 'functions': [fn('Set', ('int', 'a'), id='Set(int)'), fn('Set', ('bool', 'a'), id='Set(bool)')]}
        self.trace([overload], 'class Motor { public: void Set(int a); };', 1, 'Set(bool): 設計にあるが')
        self.trace([overload], 'class Motor { public: void Set(bool a); void Set(int a); };', 0)
        same = {'name': 'Motor', 'functions': [fn('Set', ('int32_t', 'v'), ('ns::Req const&', 'r'), ret='Result')]}
        self.trace([same], 'class Motor { public: ns::Result Set(const std::int32_t v, const Req& r) noexcept; };', 0, 'WARN 0 件')
        self.trace([{'name': 'Motor', 'functions': [fn('Set', ('unknown', 'v'))]}], 'class Motor { public: void Set(int v); };', 1, 'unknown')
        inherited = [{'name': 'IMotor', 'functions': [fn('Get', ret='int', is_pure_virtual=True)]}, {'name': 'Motor', 'functions': [fn('Init')]}]
        header = 'class IMotor { public: virtual int Get() = 0; };\nclass Motor : public IMotor { public: void Init(); int Get() override; };'
        self.trace(inherited, header, 0, 'WARN 0 件')
        self.trace(inherited, header.replace(' = 0', ''), 1, '純粋仮想')

    def extract(self, html, encoding='utf-8'):
        (self.folder/'a.html').write_bytes(html.encode(encoding))
        r = run_py(self.DIR/'scripts/extract_nextdesign_html.py', self.folder/'a.html', '-o', self.folder/'a.json')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return json.loads((self.folder/'a.json').read_text(encoding='utf-8'))

    def test_html_keeps_all_text(self):
        for html, expected in [
                ('<div>範囲は 0 から 100。<span>単位は rpm。</span></div><p>段落', ['範囲は 0 から 100。単位は rpm。', '段落']),
                ('<ul><li>範囲外のとき<ul><li>false を返す</li></ul></li><li>それ以外</li></ul>', ['- 範囲外のとき', '  - false を返す', '- それ以外']),
                ('<p>std::array<std::uint8_t, 8> と Queue<Data> と <b>太字</b></p>', ['std::array<std::uint8_t, 8> と Queue<Data> と 太字']),
                ('<pre>@startuml\nA -> B : f()\n@enduml</pre>', ['@startuml\nA -> B : f()\n@enduml'])]:
            with self.subTest(html=html):
                for encoding in ('utf-8', 'cp932', 'utf-8-sig'):
                    sections = self.extract('<h2>Motor</h2>' + html, encoding)['sections']
                    self.assertEqual([(s['heading'], s['paragraphs']) for s in sections], [('Motor', expected)])

    def test_html_tables_and_figures(self):
        rows = ('<tr><th>クラス</th><th>名前</th><th>引数</th></tr><tr><td rowspan=2>Motor</td><td>Set</td><td><p>int a</p><p>bool b</p></td></tr>'
                '<tr><td>Stop</td><td>一覧<table><tr><th>型</th><th>名</th></tr><tr><td>int</td><td>c</td></tr></table></td></tr>')
        table = self.extract(f'<table><caption>操作</caption>{rows}</table>')['sections'][0]['tables']
        self.assertEqual(table, [{'caption': '操作', 'headers': ['クラス', '名前', '引数'],
                                  'rows': [['Motor', 'Set', 'int a\nbool b'], ['Motor', 'Stop', '一覧\n型 | 名\nint | c']]}])
        vertical = self.extract('<table><tr><th>名前</th><td>Set</td></tr><tr><th>戻り値</th><td>bool</td></tr></table>')
        self.assertEqual(vertical['sections'][0]['tables'][0], {'caption': '', 'headers': [], 'rows': [['名前', 'Set'], ['戻り値', 'bool']]})
        figure = self.extract('<title>設計書</title><h2>図</h2><svg><title>起動</title><text>App</text><text><tspan>Init</tspan><tspan>()</tspan></text></svg>')
        self.assertEqual((figure['title'], figure['sections'][0]['images']), ('設計書', [{'alt': '起動', 'src': '', 'texts': ['App', 'Init()']}]))


class ExtensionManifestTests(TemporaryCase):
    """nextdesign-extension の検査。公式の一覧と形に合わないものを通さず、公式サンプルにある書き方を不合格にしない。"""
    SKILL = ROOT/'skills/nextdesign-extension'
    USING = 'using NextDesign.Desktop;\n'
    RUN = 'public void Run(ICommandContext context, ICommandParams parameters) { }\n'
    SAVE = 'public void Save(IEventContext context, IEventParams eventParams) { }\n'

    def manifest(self, *controls, events=None, main='main.cs', **top):
        points = {'ribbon': {'tabs': [{'id': 'Ext.T', 'label': 't', 'groups': [{
                      'id': 'Ext.G', 'label': 'g', 'controls': list(controls) or [self.button()]}]}]},
                  'commands': [{'id': 'Ext.Command.Run', 'execFunc': 'Run'}], **({'events': events} if events else {})}
        return {'name': 'Ext', 'main': main, 'lifecycle': 'project', 'extensionPoints': points, **top}

    @staticmethod
    def button(rid='Ext.B', **keys):
        keys = {'id': rid, 'type': 'Button', 'label': 'b', 'command': 'Ext.Command.Run', **keys}
        return {k: v for k, v in keys.items() if v is not None}

    def validate(self, files, expected, message='', version=5, publish=None):
        """expected は ERROR / WARN / OK。files の値が dict なら JSON にして書く。"""
        folder = Path(tempfile.mkdtemp(dir=self.folder))/'Ext'
        args = ['--nd-version', version] + (['--publish-dir', folder.parent/'out'] if publish is not None else [])
        for root, items in ((folder, files), (folder.parent/'out', publish or {})):
            for name, text in items.items():
                (root/name).parent.mkdir(parents=True, exist_ok=True)
                (root/name).write_text(json.dumps(text, ensure_ascii=False) if isinstance(text, dict) else text, encoding='utf-8')
        r = run_py(self.SKILL/'scripts/validate_manifest.py', folder, *args)
        self.assertIn(r.returncode, (0, 1), r.stderr)
        self.assertEqual('ERROR' if 'ERROR  ' in r.stdout else 'WARN' if 'WARN   ' in r.stdout else 'OK', expected, r.stdout + r.stderr)
        self.assertEqual(r.returncode, int(expected == 'ERROR'))
        self.assertIn(message, r.stdout)

    def test_official_writing_is_accepted(self):
        good = {'manifest.json': self.manifest(), 'main.cs': self.USING + self.RUN}
        self.validate(good, 'OK')
        commented = json.dumps(self.manifest(), ensure_ascii=False).replace('"main"', '// 入口\n"homepage": "https://example.com/a", /* x */ "main"')
        self.validate({**good, 'manifest.json': commented}, 'OK')
        self.validate({**good, 'manifest.json': self.manifest(**{'$schema': 'x', 'baseProfile': 'UML'})}, 'OK')
        self.validate({**good, 'manifest.json': self.manifest(baseprofile='UML')}, 'OK', version=3)
        self.validate({'manifest.json': self.manifest(), 'main.cs': '#load "sub/run.cs"\n', 'sub/run.cs': self.USING + self.RUN}, 'OK')
        events = {'project': {'onBeforeSave': 'Save', 'onAfterAutoLoad': 'Save'}, 'models': [{'class': 'A', 'onFieldChanged': 'Save'}],
                  'informations': [{'information': 'Error', 'onDoubleClick': 'Save'}]}
        self.validate({'manifest.json': self.manifest(events=events), 'main.cs': self.USING + self.RUN + self.SAVE}, 'OK')
        self.validate({**good, 'manifest.json': self.manifest({'id': 'Ext.S', 'type': 'SplitButton', 'label': 's', 'command': 'Ext.Command.Run', 'controls': [
            {'id': 'Ext.M', 'type': 'Menu', 'label': 'm', 'controls': [self.button()]}]})}, 'OK')
        example = re.findall(r'```json\n("(?:ribbon|commands|events)".*?)```', (self.SKILL/'references/manifest-spec.md').read_text(encoding='utf-8'), re.DOTALL)
        points = json.loads('{' + ','.join(example) + '}')
        self.validate({'manifest.json': {'name': 'MyExtension', 'main': 'main.cs', 'lifecycle': 'project', 'extensionPoints': points},
                       'resources/check32.png': '', 'main.cs': self.USING + self.RUN.replace('Run', 'RunCheck') + self.SAVE.replace('Save', 'ProjectOnBeforeSave')
                       + self.SAVE.replace('Save', 'FunctionOnAfterNew')}, 'OK')

    def test_silent_mistakes_in_the_manifest_are_errors(self):
        # どれも Next Design は何も言わない。前の版は合格にしていた
        def swap(manifest, old, new):
            return json.dumps(manifest, ensure_ascii=False).replace(old, new)
        button = self.button
        for name, manifest, message in [
                ('領域の綴り', swap(self.manifest(events={'project': {'onBeforeSave': 'Save'}}), '"events"', '"event"'), "'events' の綴り違い"),
                ('tabs の綴り', swap(self.manifest(), '"tabs"', '"tab"'), "'tabs' の綴り違い"),
                ('キーの綴り', self.manifest(button(imageSmal='a.png')), "'imageSmall' の綴り違い"),
                ('type なし', self.manifest(button(type=None)), 'type が無い'), ('command なし', self.manifest(button(command=None)), 'command が無い'),
                ('visible が真偽値', self.manifest(button(visible=False)), 'visible は文字列'), ('id が数値', self.manifest(button(5)), '文字列で書く'),
                ('4つ以上積む', self.manifest({'id': 'Ext.S', 'type': 'StackPanel', 'controls': [button(f'Ext.B{i}') for i in range(4)]}), '3 つまで'),
                ('中に置けない種類', self.manifest({'id': 'Ext.S', 'type': 'SplitButton', 'label': 's', 'command': 'Ext.Command.Run', 'controls': [button()]}), '置けない'),
                ('イベント名の綴り', self.manifest(events={'models': [{'onFieldChagned': 'Save'}]}), "'onFieldChanged' の綴り違い"),
                ('単数形の領域', self.manifest(events={'information': [{'onShow': 'Save'}]}), "'informations' の綴り違い"),
                ('配列で書いた project', self.manifest(events={'project': [{'onBeforeSave': 'Save'}]}), 'オブジェクト'),
                ('配列でない models', self.manifest(events={'models': {'onAfterNew': 'Save'}}), '配列'),
                ('同じキーが2回', swap(self.manifest(), '"main"', '"name": "Ext", "main"'), '2回ある')]:
            with self.subTest(name):
                self.validate({'manifest.json': manifest, 'main.cs': self.USING + self.RUN + self.SAVE}, 'ERROR', message)
        source = {'main.cs': self.USING + self.RUN + self.SAVE}
        self.validate({'manifest.json': self.manifest(baseProfiles=[{'name': 'A'}]), **source}, 'ERROR', 'baseprofile', version=3)
        self.validate({'manifest.json': self.manifest(events={'project': {'onAfterAutoLoad': 'Save'}}), **source}, 'ERROR', 'V5.x から', version=4)
        # 版が上がれば正しくなりうるものは WARN にとどめる
        self.validate({'manifest.json': self.manifest(events={'models': [{'onAfterCopy': 'Save'}]}), **source}, 'WARN', 'onAfterCopy')
        self.validate({'manifest.json': self.manifest(baseprofile='UML'), **source}, 'WARN', 'baseProfile')
        r = run_py(self.SKILL/'scripts/validate_manifest.py', self.folder)
        self.assertEqual((r.returncode, '--nd-version' in r.stderr), (2, True))
        self.assertEqual(run_py(self.SKILL/'scripts/validate_manifest.py', '--help').returncode, 0)

    def test_handlers_need_the_right_declaration(self):
        for name, source, message in [
                ('引数なし', 'public void Run() { }', '宣言が違う'), ('引数の順', 'public void Run(ICommandParams p, ICommandContext c) { }', '宣言が違う'),
                ('イベントの型', 'public void Run(IEventContext c, IEventParams p) { }', '宣言が違う'), ('private', 'private ' + self.RUN[7:], '宣言が違う'),
                ('コメントの中', '// ' + self.RUN, '実装されていない'), ('クラスの中', 'public class A { ' + self.RUN + ' }', 'クラスで包まない')]:
            with self.subTest(name):
                self.validate({'manifest.json': self.manifest(), 'main.cs': self.USING + source}, 'ERROR', message)
        body = 'string s = "}"; char c = \'{\'; var t = @"c:\\"; /* { */ '
        self.validate({'manifest.json': self.manifest(), 'main.cs': self.USING + self.RUN.replace('{ }', '{ ' + body + '}').replace('void', 'async void')}, 'OK')
        self.validate({'manifest.json': self.manifest(), 'main.cs': self.USING + self.RUN.replace('{ }', '{ File.Delete("a"); }')}, 'WARN', 'using System.IO;')
        self.validate({'manifest.json': self.manifest(), 'main.cs': self.USING + self.RUN.replace('{ }', '{ System.IO.File.Delete("a"); }')}, 'OK')
        template = {f: (self.SKILL/f'assets/templates/{f}.template').read_text(encoding='utf-8') for f in ('manifest.json', 'main.cs')}
        self.validate({**template, 'resources/run32.png': ''}, 'OK', version=3)

    def test_dll_project(self):
        project, entry = ((self.SKILL/f'assets/templates/dll/Extension.{f}.template').read_text(encoding='utf-8') for f in ('csproj', 'cs'))
        good = {'manifest.json': self.manifest(main='Ext.dll'), 'Ext.csproj': project, 'Entry.cs': entry}
        self.validate(good, 'OK', version=3)
        moved = {**good, 'Entry.cs': entry.replace('void Run(', 'void Other('), 'Helper.cs': 'public class Helper { ' + self.RUN + '}'}
        self.validate(moved, 'ERROR', 'クラス Helper にある')
        self.validate({**good, 'Ext.csproj': project.replace('<Nullable>', '<AssemblyName>Other</AssemblyName><Nullable>')}, 'ERROR', 'Other.dll')
        # リンクした共有ソースにあるハンドラと、外した tests/ の IExtension
        partial = {**good, 'Entry.cs': entry.replace('public class', 'public partial class').replace('void Run(', 'void Other('),
                   '../shared/a/Run.cs': 'public partial class MyExtensionEntry { ' + self.RUN + '}', 'tests/Fake.cs': entry.replace('MyExtensionEntry', 'Fake'),
                   'Ext.csproj': project.replace('</Project>', '<ItemGroup><Compile Remove="tests\\**" /><Compile Include="..\\shared\\**\\*.cs" /></ItemGroup></Project>')}
        self.validate(partial, 'OK')
        out = {'manifest.json': good['manifest.json'], 'Ext.dll': ''}
        self.validate(good, 'OK', publish=out)
        self.validate(good, 'ERROR', 'ソースと違う', publish={**out, 'manifest.json': '{}'})
        label = {**good, 'manifest.json': self.manifest(self.button(label='%Run.Label%'), main='Ext.dll'),
                 'locale.ja.json': {'locale': 'ja', 'resourceStrings': {'Run.Label': '実行'}}}
        self.validate(label, 'OK')
        self.validate(label, 'ERROR', 'locale.ja.json が出力に無い', publish={**out, 'manifest.json': label['manifest.json']})
        self.validate({**label, 'locale.ja.json': {'Run.Label': '実行'}}, 'WARN', 'resourceStrings')
        self.validate({**label, 'locale.en.json': {'locale': 'en', 'resourceStrings': {}}}, 'WARN', 'locale.en.json: Run.Label')


class SharedReadingTests(TemporaryCase):
    """別々に配るスキルに同じ読み方のコードを置いてある所が、ずれていないこと。"""
    LEDGERS = {'cpp14-code-review': 'check_review_log.py', 'cpp14-defect-analysis': 'check_defect_log.py',
               'nextdesign-cpp14-implementation': 'check_traceability.py', 'cpp14-unit-test': 'check_test_results.py'}

    def test_ledger_tables_are_read_by_the_same_code(self):
        blocks = set()
        for skill, script in self.LEDGERS.items():
            text = (ROOT/'skills'/skill/'scripts'/script).read_text(encoding='utf-8')
            head, _, rest = text.partition('# --- 台帳の表の読み方（')
            self.assertTrue(rest, skill)
            blocks.add(rest.partition('\n')[2].partition('# --- ここまで ---')[0])
        self.assertEqual(len(blocks), 1)

    def test_headers_are_read_by_the_same_code(self):
        spec = Lazy('cpp14-unit-test/scripts/extract_spec.py')
        header = Lazy('nextdesign-cpp14-implementation/scripts/cpp_header.py')
        for name in ('read_source blank mask_cpp template_end split_top_level split_parameter declaration_prefix doc_comments read_doxygen').split():
            with self.subTest(name=name):
                self.assertEqual(inspect.getsource(getattr(spec, name)), inspect.getsource(getattr(header, name)))
        for name in 'CPP_FRAGMENTS CLASS LEADING_MACRO AFTER_PARAMETERS NAMESPACE TAG INLINE_TAG PARAM'.split():
            self.assertEqual(getattr(spec, name).pattern, getattr(header, name).pattern, name)
        text = ('namespace a {\nclass M : public I {\npublic:\n  explicit M(int a);\n  bool F(const std::array<int, 2>& x, void (*cb)(int)) const;\n'
                '  template <typename T> void G(T v = T{}) __attribute__((weak));\n  bool operator==(const M& o) const;\n  int x[sizeof(int)];\n'
                'private:\n  struct N { int H() { return (1); } };\n};\n}\nvoid Free();\n')
        path = self.file('a.h', text)
        mine = [(f.cls, f.name, [t for t, _ in f.params], f.line) for f in header.read_header(path)[0] if f.kind == 'member']
        theirs = [(fn['class'], fn['name'], types, fn['line']) for fn, types, *_ in spec.extract_header(path, [])]
        self.assertEqual(sorted(mine), sorted(theirs))
        self.assertEqual(len(mine), 4)


class CodeReviewTests(TemporaryCase):
    SCAN = ROOT/'skills/cpp14-code-review/scripts/scan_cpp_rules.py'
    LOG = ROOT/'skills/cpp14-code-review/scripts/check_review_log.py'
    HEAD = '| ID | 重大度 | 状態 | 対応/理由 |\n|---|---|---|---|\n'

    def scan(self, *args):
        out = self.folder/'scan.json'
        r = run_py(self.SCAN, *args, '-o', out, cwd=self.folder)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return json.loads(out.read_text(encoding='utf-8'))['findings'], r

    def rules(self, code, name='a.cpp'):
        p = self.file(name, code)
        return [(x['rule'], x['line'], x['confidence']) for x in self.scan(p)[0]]

    def test_scan_reaches_code_after_apostrophes_and_sjis(self):
        # ' や Shift_JIS の1文字で文字リテラルが閉じなくなり、その先が全部走査から消えていた
        tail = 'void f(std::int32_t raw) {\n    goto end;\nend:\n    g((int)raw);\n}\n'
        for head in ["constexpr std::uint32_t kPeriod = 10'000U;\n", "#error can't build\n",
                     'const char* kMode = "機能表示"; // ソ\n', 'const char* kRaw = R"(it\'s ")";\n']:
            for enc in ('utf-8', 'utf-8-sig', 'cp932'):
                with self.subTest(head=head, enc=enc):
                    p = self.folder/'a.cpp'
                    p.write_bytes((head + tail).encode(enc))
                    found = {(x['rule'], x['line']) for x in self.scan(p)[0]}
                    self.assertLessEqual({('CTRL-001', 3), ('CAST-001', 5)}, found)

    def test_scan_finds_common_forms(self):
        fn = 'void f(std::int32_t a, bool b) {\n%s\n}\n'
        for code, hit in [
                (fn % 'g((uint8_t)0xFF);', ('CAST-001', 2, 'high')), (fn % 'g((Speed)a);', ('CAST-001', 2, 'medium')),
                (fn % 'g((volatile uint32_t*)a);', ('CAST-001', 2, 'high')),
                (fn % 'g(100U);', ('MNT-002', 2, 'medium')), (fn % 'g(0x40021000);', ('MNT-002', 2, 'medium')),
                (fn % 'g(1.5F);', ('MNT-002', 2, 'medium')),
                (fn % 'const std::uint32_t duty = (kPeriod * static_cast<std::uint32_t>(a)) / 3000U;', ('MNT-002', 2, 'medium')),
                ('std::int32_t C::Limit() const { return 3000; }\n', ('MNT-002', 1, 'medium')),
                ('void f(const std::int32_t a) { g(a, 3000U); }\n', ('MNT-002', 1, 'medium')),
                (fn % 'if (b) { g(); }\nelse a = 2;', ('CTRL-003', 3, 'high')),
                (fn % 'if (b) { g(); }\nwhile (b) g();', ('CTRL-003', 3, 'high')),
                (fn % 'switch (m) {\ncase M::kA: if (b) { break; }\ncase M::kB: break;\ndefault: break; }', ('CTRL-004', 4, 'medium')),
                (fn % 'switch (m) {\ncase M::kA: g(); // fall through\ncase M::kB: break;\ndefault: break; }', ('CTRL-004', 4, 'medium')),
                ('using namespace std;\n', ('BAN-002', 1, 'high')),
                ('class alignas(8) P {\npublic: P(std::int32_t a);\n};\n', ('CLS-001', 2, 'medium')),
                ('class API P {\npublic: P(std::int32_t a, bool b = true);\n};\n', ('CLS-001', 2, 'medium')),
                ('void P::F(std::int32_t n) noexcept(true) { this->F(n); }\n', ('FUNC-001', 1, 'medium')),
                ('int GetDomain(bool a);\n', ('TYPE-001', 1, 'medium'))]:
            with self.subTest(code=code):
                self.assertIn(hit, self.rules(code))

    def test_scan_ignores_legal_forms(self):
        fn = 'std::int32_t f(std::int32_t a, bool Ready) {\n%s\n}\n'
        for code in ['if (Ready) { g(); } else if (a) { h(); } else { k(); }', 'do { g(); } while (Ready);', '(void)a;',
                     'g(sizeof(uint8_t) * a, (kMax) * a, (Offset) - a);', 'g(0.0F, 1U, 0x02U, 1.0);',
                     'const std::uint32_t limit = 3000U;', 'static const std::uint32_t kMax[] = {3000U * kScale, 10U};', 'std::uint32_t const limit{3000U};',
                     'const Config config = {Mode::kRun, 100U};', 'const auto timeout = std::chrono::milliseconds{100};', 'const auto kWait = Ms(100);',
                     'constexpr std::uint32_t kB = Scale(100U);', 'enum class E : std::uint8_t { kA = 10 };', '#define X 100', '#if X\ng();\n#else\nh();\n#endif',
                     'switch (m) {\ncase M::kA:\ncase M::kB: { g(); break; }\ncase M::kC: if (Ready) { return a; } else { return 0; }\n'
                     'case M::kD: throw a;\ndefault: break; }', 'const char* p = "motor";']:
            with self.subTest(code=code):
                self.assertEqual([x for x in self.rules(fn % code) if x[0] != 'POL-001'], [])  # throw の方針は別
        self.assertEqual(self.rules('int main() { return 0; }\n'), [])

    def test_diff_mode_compares_the_same_file(self):
        self.file('src/a.cpp', 'using namespace a;\nusing namespace b;\n')
        def scope(**entry):
            return self.file('scope.json', json.dumps({'mode': 'diff', 'policy': {}, 'files': [entry]}))
        for name in ('src/a.cpp', './src/a.cpp', str(self.folder/'src/a.cpp')):
            with self.subTest(name=name):
                found = self.scan('--scope', scope(path=name, changed_lines=[[2, 2]]))[0]
                self.assertEqual([x['in_diff'] for x in found], [False, True])
        self.assertEqual([x['in_diff'] for x in self.scan('--scope', scope(path='src/a.cpp', changed_lines=[]))[0]], [False, False])
        r = run_py(self.SCAN, '--scope', scope(path='src/a.cpp'), cwd=self.folder)
        self.assertEqual(r.returncode, 1)
        self.assertIn('changed_lines が無い', r.stderr)

    def test_tool_log_and_skipped_files(self):
        src = self.file('src/a.cpp', '\nusing namespace b;\n')
        self.file('src/build/gen.cpp', 'using namespace c;\n')
        note = self.file('note.txt', 'x\n')
        log = self.folder/'tidy.log'
        text = '%s:2:1: warning: demo [cert-x]\r\nC:\\far\\b.cpp:7:3: error: demo [cert-y]\r\n' % src.resolve()
        for enc in ('utf-8', 'utf-16'):  # PowerShell 5.1 の > は UTF-16 で保存する
            with self.subTest(enc=enc):
                log.write_bytes(text.encode(enc))
                scope = self.file('scope.json', json.dumps({'mode': 'diff', 'files': [{'path': 'src/a.cpp', 'changed_lines': [[2, 2]]}]}))
                found = {x['rule']: x for x in self.scan('--scope', scope, '--tidy-log', log)[0]}
                self.assertTrue(found['cert-x']['in_diff'])
                self.assertEqual((found['cert-y']['line'], found['cert-y']['confidence']), (7, 'high'))
        log.write_text('Suppressed 3 warnings\n', encoding='utf-8')
        found, r = self.scan(self.folder/'src', note, '--tidy-log', log)
        self.assertIn('1件も取り込めない', r.stderr)
        self.assertIn('note.txt', r.stdout)
        self.assertIn('build', r.stdout)
        self.assertEqual(len(found), 1)

    def test_review_log_reads_every_row(self):
        done = '| RV-001 | 中 | fixed | 直した |\n'
        for rest, code, msg in [('\n| RV-002 | 高 | open | |\n', 1, 'RV-002 が open'), ('RV-002 | 高 | open | |\n', 1, 'RV-002 が open'),
                                ('| | 高 | open | |\n', 1, 'ID が空'), ('| RV-002 | 中 | rejected | - |\n', 1, '対応/理由が空'),
                                ('| RV-002 | 中 | fixed | |\n', 1, '対応/理由が空'), ('| RV-002 | 中 | rejected | `a \\| b` は仕様 |\n', 0, '合格')]:
            with self.subTest(rest=rest):
                r = run_py(self.LOG, self.file('log.md', self.HEAD + done + rest))
                self.assertEqual(r.returncode, code, r.stdout)
                self.assertIn(msg, r.stdout)

    def test_review_log_before_the_fix(self):
        log = self.file('log.md', self.HEAD + '| RV-001 | 高 | open | |\n')
        self.assertEqual(run_py(self.LOG, log).returncode, 1)
        r = run_py(self.LOG, log, '--allow-open')
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('open が 1 件', r.stdout)
        bad = self.file('bad.md', self.HEAD + '| RV-001 | 高 | 様子見 | |\n')
        self.assertEqual(run_py(self.LOG, bad, '--allow-open').returncode, 1)
        # 雛形を写しただけの台帳は合格しない
        r = run_py(self.LOG, ROOT/'skills/cpp14-code-review/assets/templates/review-log.md', '--allow-open')
        self.assertEqual(r.returncode, 1)
        self.assertIn('1件も登録されていない', r.stdout)


class DefectAnalysisTests(TemporaryCase):
    LOG = ROOT/'skills/cpp14-defect-analysis/scripts/check_defect_log.py'
    HEAD = '| ID | 順 | 検証方法 | 検証結果 | 状態 |\n|---|---|---|---|---|\n'
    DONE = '| HY-001 | 1 | ログを見る | 出た | confirmed |\n'

    def test_open_after_a_blank_line_is_found(self):
        for rest, msg in [('\n| HY-002 | 2 | | | open |\n', 'HY-002 が未検証'), ('HY-002 | 2 | | | open |\n', 'HY-002 が未検証'),
                          ('| | 2 | | | open |\n', 'ID が空'), ('| HY-002 | 2 | 見る | 未記入 | rejected |\n', '検証結果が空')]:
            with self.subTest(rest=rest):
                r = run_py(self.LOG, self.file('h.md', self.HEAD + self.DONE + rest))
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn(msg, r.stdout)
        r = run_py(self.LOG, ROOT/'skills/cpp14-defect-analysis/assets/templates/hypotheses.md')
        self.assertEqual(r.returncode, 1, '雛形を写しただけの台帳は合格しない')

    def test_unresolved_keeps_open_as_a_remaining_issue(self):
        rows = '| HY-001 | 1 | ログを見る | 出ない | rejected |\n| HY-002 | 2 | 測る | 決め手なし | open |\n'
        log = self.file('h.md', self.HEAD + rows)
        self.assertEqual(run_py(self.LOG, log).returncode, 1)
        r = run_py(self.LOG, log, '--unresolved')
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('判断保留の仮説が 1 件', r.stdout)
        log = self.file('h.md', self.HEAD + rows.replace('open', 'running'))
        self.assertEqual(run_py(self.LOG, log, '--unresolved').returncode, 1)

    def test_horizontal_greps_hit_common_forms(self):
        text = (ROOT/'skills/cpp14-defect-analysis/references/defect-patterns.md').read_text(encoding='utf-8')
        greps = {sec.split(':')[0]: re.findall(r"grep (-\w+) '([^']+)'", sec) for sec in text.split('### PTN-')[1:]}
        for flags, pattern in sum(greps.values(), []):
            self.assertNotIn('P', flags, '-E と -P は一緒に使えず、必ず終了 2 になる')
            self.assertNotIn('(?', pattern)
        for ptn, lines in {
                'INT-001': ['void TIM2_IRQHandler(void)', 'ISR(TIMER1_OVF_vect)', 'void PulseIsr()', 'void uart_isr()', 'static std::uint8_t s_buf[8];'],
                'MEM-002': ['for (int i = 0; i <= kMaxCount; ++i)', 'for (int i = 0; i <= BUF_SIZE; ++i)'],
                'TIME-001': ['if (HAL_GetTick() > start)', 'if (millis() > t0)', 'if (now > deadline)'],
                'TYPE-001': ['std::uint32_t n = 0; if (n - 1 >= 0)'],
                'TYPE-002': ['auto v = (std::uint8_t)y;', 'auto w = (uint8_t)0xFF;', 'auto s = static_cast<std::uint8_t>(y);'],
                'TYPE-004': ['auto f = (const Frame*)raw;', 'auto p = (std::uint32_t*)&rx_buffer[0];']}.items():
            for line in lines:
                with self.subTest(ptn=ptn, line=line):
                    self.assertTrue([p for f, p in greps[ptn] if re.search(p, line, re.I if 'i' in f else 0)])


class UnitTestSkillTests(TemporaryCase):
    DIR = ROOT/'skills/cpp14-unit-test/scripts'
    DOC = '    /**\n     * @brief x\n     * @sideeffect なし\n     */\n    '

    def spec(self, text, name='a.h', code=0, enc='utf-8'):
        path, out = self.folder/name, self.folder/'spec.json'
        path.write_bytes(text.encode(enc))
        r = run_py(self.DIR/'extract_spec.py', path, '-o', out)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return json.loads(out.read_text(encoding='utf-8'))['functions'], r.stdout

    def test_extract_keeps_every_class_and_function(self):
        # 公開用マクロなどが付いたクラスは「関数 0 件・不足 0 件」で合格し、テストが1件も作られなかった
        for head in ['class API Motor', 'class alignas(8) Motor', 'template <> class Motor<int>', 'class [[nodiscard]] Motor',
                     'class EXPORT(x) Motor final : public I', 'struct __attribute__((packed)) Motor', 'class Outer::Motor']:
            with self.subTest(head=head):
                functions, _ = self.spec(head + ' {\npublic:\n' + self.DOC + 'void F();\n};\n')
                self.assertEqual([f['name'] for f in functions], ['F'])
        for decl in ['API void F();', '__attribute__((format(printf, 1, 2))) void F();', 'DEPRECATED("x") void F();', 'void F() NOEXCEPT_;',
                     'void F() __attribute__((interrupt("IRQ")));', 'int x __attribute__((aligned(4)));\n    /** @brief x @sideeffect なし */\n    void F();']:
            with self.subTest(decl=decl):
                functions, _ = self.spec('class Motor {\npublic:\n' + self.DOC + decl + '\n};\n')
                self.assertEqual([f['name'] for f in functions], ['F'])
        good = 'class Motor {\npublic:\n' + self.DOC + 'void F();\n};\n'
        self.assertIn('a.h:10 クラスの宣言を読めません（class Box<int>::Item）',
                      self.spec(good + '\nclass Box<int>::Item { void G(); };\n', code=1)[1].replace(str(self.folder), '').replace('\\', ''))
        self.assertIn('関数が0件', self.spec('int Add(int a, int b);\n', code=1)[1])

    def test_extract_reads_line_comments_and_sjis(self):
        body = ('class Motor {\npublic:\n    /// @brief 前の説明\n\n    ///////////////\n    /// @brief 機能表示\n    /// @retval true 設定した\n'
                '    /// @retval false 範囲外\n    /// @sideeffect なし\n    // NOLINTNEXTLINE(x)\n    bool F();  ///< 末尾の説明\n'
                '    //! @brief 次\n    //! @sideeffect 状態を変える\n    void G();\n};\n')
        for name, enc in [('a.h', 'utf-8'), ('a.hh', 'cp932'), ('a.hxx', 'utf-8-sig')]:
            with self.subTest(name=name):
                functions, _ = self.spec(body, name, enc=enc)
                self.assertEqual([(f['name'], len(f['retvals']), f['sideeffect']) for f in functions],
                                 [('F', 2, 'なし'), ('G', 0, '状態を変える')])

    def trace(self, design_rows, log=None, code=0):
        spec = self.folder/'spec.json'
        self.spec('class Motor {\npublic:\n' + self.DOC + 'void F();\n};\n')
        design = self.file('design.md', '| テストID | 対象関数 | 期待結果 | 根拠 |\n|---|---|---|---|\n' + design_rows)
        tests = self.file('test_a.cpp', 'TEST(MotorTest, UT_Motor_F_001) { EXPECT_EQ(1, 1); }\nTEST(MotorTest, UT_Motor_F_002) { EXPECT_EQ(1, 1); }\n')
        extra = ['--review-log', self.file('log.md', log)] if log is not None else []
        r = run_py(self.DIR/'check_traceability.py', '--spec', spec, '--design', design, '--tests', tests, *extra)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return r.stdout

    def test_traceability_finds_gaps_in_the_design(self):
        ok = '| UT_Motor_F_001 | Motor::F | 0 のまま | @brief |\n'
        self.trace(ok)
        self.assertIn('同じテストID', self.trace(ok * 2, code=1))
        self.assertIn('期待結果が空', self.trace(ok + '| UT_Motor_F_002 | Motor::F | | @brief |\n', code=1))
        self.assertIn('〔要記入〕', self.trace(ok + '| UT_Motor_F_002 | Motor::F | 〔要記入〕 | @brief |\n', code=1))
        # 空行の先の行と、行頭の | が抜けた行も読む
        self.assertIn('UT_Motor_F_009 に対応する', self.trace(ok + '\nUT_Motor_F_009 | Motor::F | 1 | @brief |\n', code=1))

    def test_traceability_requires_closed_reviews(self):
        ok = '| UT_Motor_F_001 | Motor::F | 0 のまま | @brief |\n'
        head = '| ID | 指摘 | 状態 | 対応/理由 |\n|---|---|---|---|\n'
        for status in ('fixed', 'accepted', '`reported`', '修正済'):
            with self.subTest(status=status):
                self.trace(ok, head + f'| RV-001 | x | {status} | 直した |\n')
        done = '| RV-001 | x | fixed | 直した |\n'
        for log in (head + '| RV-001 | x | open | |\n', head + '| RV-001 | x | 対応中 | |\n', head + '| RV-001 | x | pending | |\n',
                    head + '| RV-001 | x | | |\n', head + '| RV-001 | x | **open** | |\n', head + '| RV-001 | x | fixed | |\n',
                    head + done + '\n| RV-002 | x | open | |\n', head + done + 'RV-002 | x | open | |\n', head + done * 2,
                    head.replace('状態', 'ステータス') + '| RV-001 | x | open | |\n', head, '',
                    (ROOT/'skills/cpp14-unit-test/assets/templates/review-log.md').read_text(encoding='utf-8')):
            with self.subTest(log=log[-60:]):
                self.trace(ok, log, code=1)


class RuleIndexTests(TemporaryCase):
    SCRIPT = ROOT/'skills/cpp14-rule-reference/scripts/rule_index.py'

    def run_script(self, *args):
        return run_py(self.SCRIPT, *args)

    def test_build_marks_definitions_and_find_lists_them_first(self):
        local = self.folder/'local'
        self.file('local/autosar/g.txt', 'See A7-1-2 below.\nRule A7-1-2 (required, implementation)\n本文\n')
        self.file('local/cert/c.md', 'EXP53-CPP. Do not read uninitialized memory\n')
        self.assertEqual(self.run_script('find', 'A7-1-2', '--local', local).returncode, 2)  # 索引がまだ無い
        r = self.run_script('build', '--local', local)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.run_script('find', 'a7-1-2', 'EXP53-CPP', '--local', local)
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

    def test_build_reads_numbers_as_they_appear_in_documents(self):
        # 日本語に接した番号・CERT C・見出しの形・PDF 由来のハイフン・Shift_JIS を「資料に無い」と答えていた
        local = self.folder/'local'
        self.file('local/cert/c.md', '目次\n2.1 DCL50-CPP. Do not define a C-style variadic function\nSee INT32-C and DCL50-CPP.\n')
        self.file('local/autosar/pdf.txt', 'Rule A5\u20111\u20131 (required, implementation)\n')
        (local/'inhouse').mkdir()
        (local/'inhouse/p.txt').write_bytes('本規約M5-0-5は対象外とする\n'.encode('cp932'))
        r = self.run_script('build', '--local', local)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.run_script('find', 'DCL50-CPP', 'INT32-C', 'A5-1-1', 'M5-0-5', '--local', local)
        self.assertEqual(r.returncode, 0, r.stdout)
        lines = r.stdout.splitlines()
        self.assertRegex(lines[0], r'^DCL50-CPP  CERT C\+\+  定義 .* l\.2$')
        self.assertRegex(lines[1], r'^DCL50-CPP  CERT C\+\+  言及 .* l\.3$')
        self.assertRegex(lines[2], r'^INT32-C  CERT C  言及')
        self.assertRegex(lines[3], r'^A5-1-1  AUTOSAR C\+\+14  定義\(required\)')
        self.assertRegex(lines[4], r'^M5-0-5  AUTOSAR C\+\+14  言及')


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

    def test_extract_reads_quotes_and_lists_but_not_samples(self):
        # 引用とリストの中の図を黙って飛ばし、書き方の見本（4つの囲みの中）を図として検査していた
        md = self.file('doc.md', '> ```mermaid\n> flowchart TB\n>   A-->B\n> ```\n\n- ```mermaid\n  graph LR\n  ```\n\n'
                       '````markdown\n```mermaid\n[図の本文]\n```\n````\n\n```mermaid\npie\n```\n')
        self.assertEqual(mermaid_check.extract(str(md)), [(2, 'flowchart TB\n  A-->B'), (7, '  graph LR'), (17, 'pie')])

    def test_symbols_in_file_name_do_not_break_rendering(self):
        # 図の番号に文書名を入れていたので、v1.2 や (案) のある文書では正しい図が全部「構文エラー」になっていた
        md = self.file('v1.2 手順書(案).md', '```mermaid\nflowchart LR\n  A[受付] --> B[確認]\n```\n\n```mermaid\nsequenceDiagram\n  A->>B: 要求\n```\n')
        r = run_py(ROOT/'skills/markdown-doc/scripts/check_mermaid.py', md, '--no-install')
        if r.returncode == 2:
            self.skipTest('mermaid を描く道具が無い')
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('うち 1 枚は構文だけ', r.stdout)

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


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'ffmpeg が無い')
class FootageEditTests(TemporaryCase):
    """footage-edit。小さい合成素材（160x90・20fps）を本物の ffmpeg で切ってつなぐ"""
    SCRIPTS = ROOT/'skills/footage-edit/scripts'
    TONE = 'sine=frequency=300:sample_rate=48000'

    def ffmpeg(self, *args):
        r = subprocess.run(['ffmpeg', '-y', '-hide_banner', '-loglevel', 'error', *map(str, args)], capture_output=True,
                           text=True, encoding='utf-8', stdin=subprocess.DEVNULL, cwd=self.folder)
        self.assertEqual(r.returncode, 0, r.stderr)

    def footage(self, name, seconds, video='color=c=red:s=160x90:r=20', audio=TONE, audio_seconds=None, *extra):
        sound = ['-f', 'lavfi', '-t', audio_seconds or seconds, '-i', audio] if audio else []
        self.ffmpeg('-f', 'lavfi', '-t', seconds, '-i', video, *sound, *extra, '-c:v', 'libx264', '-preset', 'ultrafast',
                    '-pix_fmt', 'yuv420p', self.folder/name)
        return name

    def edl(self, clips, **more):
        """clips: [(in, out) か (素材のキー, in, out)]"""
        rows = [{'id': f'c{i}', 'src': c[0] if len(c) == 3 else 'main', 'in': c[-2], 'out': c[-1]} for i, c in enumerate(clips, 1)]
        self.file('edit/edl.json', json.dumps({'sources': {'main': '../main.mp4'}, 'clips': rows, 'output': {'fps': 20}, **more}, ensure_ascii=False))

    def tool(self, name, *args):
        r = run_py(self.SCRIPTS/name, *args, cwd=self.folder)
        self.assertNotIn('Traceback', r.stderr, r.stderr)
        return r.returncode, r.stdout + r.stderr

    def render(self, *args):
        return self.tool('render.py', 'edit/edl.json', '--out', 'out.mp4', '--preview', *args)

    def check(self, *args):
        return self.tool('check.py', 'out.mp4', '--edl', 'edit/edl.json', *args)

    def colors(self):
        """書き出した動画の各コマの色（r・g・b か、どれでもなければ -）"""
        raw = subprocess.run(['ffmpeg', '-loglevel', 'error', '-i', str(self.folder/'out.mp4'), '-vf', 'scale=1:1', '-f', 'rawvideo',
                              '-pix_fmt', 'rgb24', '-'], capture_output=True, stdin=subprocess.DEVNULL).stdout
        out = ''
        for k in range(0, len(raw), 3):
            top = max(range(3), key=lambda c: raw[k + c])
            out += 'rgb'[top] if raw[k + top] > 100 > sorted(raw[k:k + 3])[1] else '-'
        return out

    def test_half_written_or_replaced_material_is_not_reused(self):
        # 書き出しを途中で止めると、壊れた途中ファイルを何度でも使い回した。素材を差し替えても古い画のままだった
        self.footage('main.mp4', 2)
        self.edl([(0, 1)])
        render = Lazy('footage-edit/scripts/render.py')

        def killed(cmd, cwd=None):
            Path(cmd[-1]).write_bytes(b'half')
            raise KeyboardInterrupt

        with patch.object(sys, 'argv', ['render.py', str(self.folder/'edit/edl.json'), '--out', str(self.folder/'out.mp4')]), \
                patch.object(render.ffutil, 'run_ok', killed), contextlib.redirect_stdout(io.StringIO()):
            self.assertRaises(KeyboardInterrupt, render.main)
        code, log = self.tool('render.py', 'edit/edl.json', '--out', 'out.mp4')
        self.assertEqual(code, 0, log)
        self.assertEqual(self.colors(), 'r' * 20)
        self.footage('main.mp4', 2, 'color=c=blue:s=160x90:r=20')
        self.tool('render.py', 'edit/edl.json', '--out', 'out.mp4')
        self.assertEqual(self.colors(), 'b' * 20)

    def test_picture_ending_before_the_sound_keeps_later_clips_in_sync(self):
        self.footage('main.mp4', 2, audio_seconds=4)
        self.edl([(1, 3), (0, 1)])
        self.assertEqual(self.render()[0], 0)
        self.assertEqual(len(self.colors()), 60)
        self.assertNotIn('の合計', self.check()[1])
        self.edl([(2.5, 3.5)])
        code, log = self.render()
        self.assertEqual(code, 2)
        self.assertIn('映像の終わり', log)

    def test_long_gap_between_frames_shows_the_earlier_picture(self):
        # コマの間が空く画面録画で、空白の途中から始まるクリップの頭に、後の画面が先に出ていた
        self.footage('main.mp4', 4, "color=c=red:s=160x90:r=20,drawbox=t=fill:c=blue:enable='gte(t,3)',select='not(between(t,1,2.99))'",
                     self.TONE, None, '-fps_mode', 'vfr')
        self.edl([(2, 4)])
        self.assertEqual(self.render()[0], 0)
        self.assertRegex(self.colors(), '^r{19,21}b{19,21}$')

    def test_b_roll_fills_exactly_its_time(self):
        # 静止画は1コマしか出ず、続けて置いた2本の間で話し手の画が1コマ光り、末尾まで届くと確認画像づくりが落ちた
        self.footage('main.mp4', 4)
        self.footage('b1.mp4', 2, 'color=c=blue:s=160x90:r=20', None)
        self.ffmpeg('-f', 'lavfi', '-i', 'color=c=lime:s=160x90', '-frames:v', 1, self.folder/'pic.png')
        src = {'main': '../main.mp4', 'b1': '../b1.mp4', 'pic': '../pic.png'}
        self.edl([(0, 4)], sources=src, overlays=[{'src': 'b1', 'in': 0, 'out': 1.5, 'at': 1}, {'src': 'pic', 'in': 0, 'out': 1.5, 'at': 2.5}])
        code, log = self.render()
        self.assertEqual(code, 0, log)
        self.assertEqual(self.colors(), 'r' * 20 + 'b' * 30 + 'g' * 30)
        self.assertNotEqual(self.check('--sheet', 'sheets')[0], 3)
        self.assertTrue((self.folder/'sheets/sheet_01.png').exists())
        self.edl([(0, 4)], sources=src, overlays=[{'src': 'b1', 'in': 0, 'out': 3, 'at': 1}])
        self.assertEqual(self.render()[0], 2)

    def test_clean_keeps_the_plan_and_relative_work_folder_works(self):
        self.footage('main.mp4', 1)
        self.edl([(0, 1)])
        self.file('edit/subs.srt', '1\n00:00:00,100 --> 00:00:00,900\nはい\n')
        for work in ('edit', 'edit/build'):
            code, log = self.render('--work', work, '--clean')
            self.assertEqual(code, 0, log)
        self.assertEqual(sorted(p.name for p in (self.folder/'edit').iterdir()), ['edl.json', 'subs.srt'])

    def test_silent_dark_and_portrait_footage(self):
        # 音の無い素材は書き出しで止まり、黒地に文字の画面は「黒画面」で不合格、縦撮りは黒帯つきの横長になっていた
        self.footage('main.mp4', 2, 'color=c=black:s=160x90:r=20,drawbox=x=10:y=10:w=12:h=8:t=fill:c=white', None)
        self.edl([(0, 2)])
        code, log = self.render()
        self.assertEqual(code, 0, log)
        code, log = self.check()
        self.assertEqual(code, 0, log)
        self.assertIn('音声が無音', log)
        self.footage('flat.mp4', 1)
        self.ffmpeg('-display_rotation', 90, '-i', 'flat.mp4', '-c', 'copy', 'main.mp4')
        self.edl([(0, 1)])
        code, log = self.tool('render.py', 'edit/edl.json', '--out', 'out.mp4')
        self.assertIn('90x160', log)
        self.assertEqual(set(self.colors()), {'r'})

    def test_vertical_captions_are_smaller_and_cropping_leaves_no_edge(self):
        self.footage('main.mp4', 1)
        self.file('edit/subs.srt', '1\n00:00:00,100 --> 00:00:00,900\nはい\n')
        render, asked = Lazy('footage-edit/scripts/render.py'), []
        real = render.ffutil.run_ok
        for size, font in ((dict(width=160, height=90), 20), (dict(width=90, height=160), 16)):
            self.edl([(0, 1)], output={**size, 'fps': 20, 'fit': 'cover'}, subtitles='subs.srt', burn_subtitles=True)
            with patch.object(sys, 'argv', ['render.py', str(self.folder/'edit/edl.json'), '--out', str(self.folder/'out.mp4')]), \
                    patch.object(render.ffutil, 'run_ok', lambda cmd, cwd=None: asked.append(' '.join(cmd)) or real(cmd, cwd)), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(render.main(), 0)
            self.assertIn(f'FontSize={font},', asked[-1])
        self.assertNotIn(',pad=', ' '.join(asked))

    def test_check_reads_the_subtitles_the_size_and_the_pauses(self):
        self.footage('main.mp4', 6, 'testsrc=s=160x90:r=20', 'anoisesrc=a=0.05:r=48000')
        self.edl([(0, 4)], subtitles='subs.srt')
        good = '1\n00:00:00,100 --> 00:00:01,500\nはい\n\n2\n00:00:02,000 --> 00:00:03,500\nいいえ\n'
        self.file('edit/subs.srt', good)
        self.assertEqual(self.render()[0], 0)
        code, log = self.check()
        self.assertEqual(code, 0, log)
        self.assertIn('プレビューのまま。EDL は 160x90', log)
        for text, word in ((good.replace('00:00:02,000 -->', '00:00:02,000 ->'), '時刻の行が読めない'), ('', '0 枚')):
            self.file('out.srt', text)
            code, log = self.check()
            self.assertEqual(code, 1, log)
            self.assertIn(word, log)
        (self.folder/'out.srt').write_bytes(good.encode('cp932'))
        self.assertEqual(self.check()[0], 2)
        self.file('out.srt', good)
        # 雑音のある素材では、書き出した音から間延びが分からない。素材側で測った無音で見る
        self.file('edit/analysis.json', json.dumps({'sources': [{'path': 'main.mp4', 'silences': [[1.0, 3.0], [5, 6]]}]}))
        code, log = self.check()
        self.assertEqual(code, 1, log)
        self.assertEqual(re.findall('無音 [^（]*', log), ['無音 1.00〜3.00秒'])

    def subtitles(self, segments, clips, *args, **more):
        self.edl(clips, **more)
        self.file('transcript.json', json.dumps({'source': 'main.mp4', 'segments': segments}, ensure_ascii=False))
        code, log = self.tool('make_subs.py', 'transcript.json', 'edit/edl.json', '--out', 'subs.srt', *args)
        self.assertEqual(code, 0, log)
        text = (self.folder/'subs.srt').read_text(encoding='utf-8')
        return [' '.join(b.split('\n')[2:]).strip() for b in text.strip().split('\n\n')]

    def test_subtitles_follow_every_use_of_a_line_but_not_other_footage(self):
        # 冒頭に複製したフックの本編側で字幕が消えていた。別の素材のクリップにも、秒が重なると字幕が付いていた
        words = [{'start': 1.0, 'end': 1.8, 'word': '結論です。'}, {'start': 5.0, 'end': 5.8, 'word': '説明です。'}]
        for segments in ([{'start': 1, 'end': 5.8, 'text': '', 'words': words}],
                         [{'start': w['start'], 'end': w['end'], 'text': w['word'], 'words': []} for w in words]):
            self.assertEqual(self.subtitles(segments, [(4.8, 6), (0.8, 2), (4.8, 6)]), ['説明です', '結論です', '説明です'])
            self.assertEqual(self.subtitles(segments, [(0.8, 2), ('screen', 4.8, 6)], sources={'main': '../main.mp4', 'screen': '../s.mp4'}), ['結論です'])
        # 間を詰めて2つのクリップに分かれた1区間は、1枚のまま
        self.assertEqual(self.subtitles([{'start': 1, 'end': 4, 'text': '続きの話', 'words': []}], [(1, 2.4), (2.8, 4)]), ['続きの話'])

    def test_subtitle_lines_fit_the_limit_they_are_checked_with(self):
        subs = Lazy('footage-edit/scripts/make_subs.py')
        for text in ('今回は 組込みソフトウェアの単体テストの自動化について話します', 'ABCを使う、とても長い名前の関数を直します'):
            self.assertTrue(all(subs.ffutil.char_width(x) <= 16 for x in subs.break_lines(text, 16)), subs.break_lines(text, 16))
        words = [{'start': 0.0, 'end': 0.28, 'word': 'はい。'}, {'start': 0.4, 'end': 2.0, 'word': '始めます。'}]
        self.assertEqual(self.subtitles([{'start': 0, 'end': 2, 'text': '', 'words': words}], [(0, 3)]), ['はい\u3000始めます'])

    def test_short_words_between_fillers_stay_and_split_fillers_are_cut(self):
        def draft(words):
            words = [dict(zip(('start', 'end', 'word'), w)) for w in words]
            self.file('t.json', json.dumps({'segments': [{'words': words}]}, ensure_ascii=False))
            self.file('a.json', json.dumps({'sources': [{'path': 'main.mp4', 'duration': 9, 'audio': {'channels': 1}, 'video': None,
                                                         'speech': [[0, 6]], 'silences': []}]}))
            code, log = self.tool('draft_edl.py', 'a.json', '--transcript', 't.json', '--out', 'edl.json')
            self.assertEqual(code, 0, log)
            clips = json.loads((self.folder/'edl.json').read_text(encoding='utf-8'))['clips']
            return ''.join(w['word'] for c in clips for w in words if c['in'] <= (w['start'] + w['end']) / 2 <= c['out'])
        self.assertEqual(draft([(0, 1, '結論は'), (1, 1.6, 'えーと'), (1.6, 2, '3倍'), (2, 2.5, 'えー'), (2.5, 6, '速くなりました')]), '結論は3倍速くなりました')
        self.assertEqual(draft([(0, 1, '結論は'), (1, 1.2, 'え'), (1.2, 1.6, 'ー'), (1.6, 3, '速い'), (3, 3.1, 'え'), (3.1, 3.2, 'っ'), (3.2, 3.5, 'と'), (3.5, 6, 'です')]), '結論は速いです')


class NarratedVideoTests(TemporaryCase):
    SCRIPTS = ROOT/'skills/narrated-video/scripts'

    @staticmethod
    def wav(seconds):
        out = io.BytesIO()
        with wave.open(out, 'wb') as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(8000)
            w.writeframes(bytes(int(8000 * seconds) * 2))
        return out.getvalue()

    def call(self, script, *argv, **patches):
        """スクリプトの main() を、通信や外部プログラムの関数だけ差し替えて呼ぶ。(終了コード, 出力) を返す"""
        module, log = Lazy(f'narrated-video/scripts/{script}.py'), io.StringIO()
        with patch.object(sys, 'argv', [script, *map(str, argv)]), contextlib.redirect_stdout(log), contextlib.ExitStack() as stack:
            for name, value in patches.items():
                stack.enter_context(patch.object(module, name, value))
            try:
                code = module.main()
            except SystemExit as e:
                code = e.code
        return code, log.getvalue()

    def voicevox(self, scenes, *more, fail=(), speaker=3):
        """(終了コード, 合成したシーンの文, narration.json)。fail に書いた文は合成に失敗する"""
        made = []

        def engine(host, path, params=None, body=None, timeout=0):
            if path == '/speakers':
                return json.dumps([{'name': n, 'styles': [{'id': i, 'name': 'ノーマル'}]} for n, i in (('ずんだもん', 3), ('四国めたん', 2))]).encode()
            if path == '/audio_query':
                if params['text'] in fail:
                    raise Lazy('narrated-video/scripts/narration_io.py').SynthError('timeout')
                made.append(params['text'])
                return json.dumps({'text': params['text']}).encode()
            return self.wav(len(body['text']) / 10) if path == '/synthesis' else b'"0"'

        self.file('scenes.json', json.dumps({'speaker': speaker, 'scenes': [dict(id=i, text=t) for i, t in scenes]}, ensure_ascii=False))
        code, log = self.call('voicevox_tts', self.folder/'scenes.json', '--out', self.folder/'public/narration', '--manifest',
                              self.folder/'narration.json', *more, call=engine)
        manifest = self.folder/'narration.json'
        return code, made, json.loads(manifest.read_text(encoding='utf-8')) if manifest.exists() else None

    def test_voice_making_resumes_and_never_keeps_an_outdated_voice(self):
        # 途中で失敗すると記録が残らず全部作り直しになり、--only では古い声・古い秒数が残って声が途中で切れた
        scenes = [('s01', 'あ' * 20), ('s02', 'い' * 30), ('s03', 'う' * 10)]
        self.assertEqual(self.voicevox(scenes, fail=['い' * 30])[:2], (3, ['あ' * 20]))
        code, made, manifest = self.voicevox(scenes)
        self.assertEqual((code, made), (0, ['い' * 30, 'う' * 10]))
        self.assertEqual([r['seconds'] for r in manifest['scenes']], [2.0, 3.0, 1.0])
        self.assertEqual(manifest['scenes'][0]['file'], 'narration/s01.wav')
        scenes[0] = ('s01', 'え' * 40)
        code, made, manifest = self.voicevox(scenes, '--only', 's03')
        self.assertEqual(made, ['え' * 40, 'う' * 10])
        self.assertEqual(manifest['scenes'][0]['seconds'], 4.0)
        code, made, manifest = self.voicevox(scenes, '--only', 's03', speaker=2)
        self.assertEqual((len(made), manifest['credit']), (3, 'VOICEVOX:四国めたん'))
        self.assertEqual(self.voicevox(scenes, '--only', 's09')[0], 2)
        # 控えを書く前の版で作った音声は、話者と文が同じなら作り直さない
        (self.folder/'public/narration/_done.json').unlink()
        self.assertEqual(self.voicevox(scenes[:2] + [('s03', 'お' * 10)], speaker=2)[1], ['お' * 10])

    def test_gemini_retries_a_timeout_and_reports_a_bad_key_as_a_key_problem(self):
        self.file('scenes.json', json.dumps({'voice': 'Puck', 'scenes': [{'id': 's01', 'text': '<breath>こんにちは'}]}, ensure_ascii=False))
        answer = json.dumps({'steps': [{'type': 'model_output', 'content': [{'type': 'audio', 'data': base64.b64encode(self.wav(1)).decode()}]}]}).encode()
        bad_key = urllib.error.HTTPError('https://example.invalid', 400, 'Bad Request', {}, io.BytesIO(b'{"error": {"message": "API key not valid."}}'))
        for replies, code in (([TimeoutError(), http.client.IncompleteRead(b''), io.BytesIO(answer)], 0), ([TimeoutError()] * 9, 3), ([bad_key], 1)):
            with patch('urllib.request.urlopen', side_effect=replies), patch('time.sleep'), patch.dict(os.environ, {'GEMINI_API_KEY': 'x'}):
                got, log = self.call('gemini_tts', self.folder/'scenes.json', '--out', self.folder/f'out{code}', '--manifest', self.folder/f'{code}.json')
            self.assertEqual(got, code, log)
        row = json.loads((self.folder/'0.json').read_text(encoding='utf-8'))['scenes'][0]
        self.assertEqual((row['subtitle'], row['seconds']), ('こんにちは', 1.3))

    def test_length_check_notices_a_timeline_older_than_the_voice(self):
        def narration(seconds, subtitle='字幕', credit=''):
            self.file('n.json', json.dumps({'credit': credit, 'scenes': [{'id': 's01', 'subtitle': subtitle, 'file': 'a.wav', 'seconds': seconds}]}))
        script = self.SCRIPTS/'timeline.py'
        narration(2)
        self.assertEqual(run_py(script, self.folder/'n.json', '--out', self.folder/'t.json').returncode, 0)
        for args, code in (((2,), 0), ((9.9,), 1), ((2, '直した字幕'), 1), ((2, '字幕', 'VOICEVOX:ずんだもん'), 1)):
            narration(*args)
            r = run_py(script, self.folder/'n.json', '--check', self.folder/'t.json', '--mp4-seconds', 2.2)
            self.assertEqual(r.returncode, code, (args, r.stdout + r.stderr))

    def test_agy_failure_still_puts_other_files_back(self):
        self.file('brief.md', 'x')
        root = self.file('src/Root.tsx', '元のまま')
        for reply, code in (((1, json.dumps({'status': 'ERROR'}), '', False), 3), ((1, '', '', True), 3), ((0, json.dumps({'status': 'SUCCESS'}), '', False), 4)):
            def agy(cmd, cwd, timeout):
                root.write_text('書き換えた', encoding='utf-8')
                self.file('extra.txt', 'x')
                return reply
            got, log = self.call('agy_task', '--workdir', self.folder, '--brief', 'brief.md', find_agy=lambda p: 'agy', run=agy)
            self.assertEqual((got, root.read_text(encoding='utf-8')), (code, '元のまま'), log)
            self.assertFalse((self.folder/'extra.txt').exists())
            self.assertEqual(len(json.loads(log)['unexpected_changes']), 2)
            shutil.rmtree(self.folder/'agy')

    def test_blender_frames_do_not_erase_other_pictures(self):
        scene, out = self.file('scene.py', ''), self.folder/'public/img/c1'
        self.file('public/img/c1/robot.png', '挿絵')
        self.file('public/img/c1/0009.png', '前の連番')

        def blender(cmd, **kwargs):
            for n in (1, 2):
                (out/f'{n:04d}.png').write_bytes(b'x')
            return subprocess.CompletedProcess(cmd, 0, '', '')
        with patch('subprocess.run', blender):
            code, log = self.call('blender_render', scene, '--out', out, '--frames', 2, find_blender=lambda p: 'blender')
        self.assertEqual(code, 0, log)
        self.assertEqual(sorted(p.name for p in out.iterdir()), ['0001.png', '0002.png', 'robot.png'])

    def test_help_explains_the_script(self):
        for name in ('gemini_tts', 'voicevox_tts', 'timeline', 'blender_render', 'contact_sheet', 'agy_task'):
            r = run_py(self.SCRIPTS/f'{name}.py', '--help')
            self.assertEqual((r.returncode, '終了コード' in r.stdout), (0, True), name)


class KnowhowTests(TemporaryCase):
    """markdown-doc の AIノウハウ記録の検査"""
    SCRIPT = ROOT/'skills/markdown-doc/scripts/check_knowhow.py'
    EXAMPLE = (ROOT/'skills/markdown-doc/examples/knowhow.md').read_text(encoding='utf-8')

    def run_check(self, text, encoding='utf-8', index=None):
        path = self.folder/'note.md'
        path.write_bytes(text.encode(encoding))
        r = run_py(self.SCRIPT, path, *(['--index', index] if index else []))
        self.assertNotIn('Traceback', r.stderr, r.stderr)
        return r.returncode, r.stdout + r.stderr

    def test_example_passes_with_bom_too(self):
        for encoding in ('utf-8', 'utf-8-sig'):
            code, log = self.run_check(self.EXAMPLE, encoding)
            self.assertEqual(code, 0, log)

    def test_other_encodings_are_unreadable_not_a_crash(self):
        self.assertEqual(self.run_check(self.EXAMPLE.replace('⇒', '->').replace('—', '-'), 'cp932')[0], 2)
        index = self.folder/'INDEX.md'
        index.write_bytes('一覧'.encode('cp932'))
        code, log = self.run_check(self.EXAMPLE, index=index)
        self.assertEqual(code, 1, log)
        self.assertIn('UTF-8', log)

    def test_reason_on_the_next_line_and_todo_in_a_prompt(self):
        # 折り返した行の「理由:」を見ず、下位の項目を別の1件に数え、プロンプトの中の TODO をひな形の残りと見ていた
        start = self.EXAMPLE.index('# 効いたポイント')
        end = self.EXAMPLE.index('\n# ', start + 1)
        points = '# 効いたポイント\n\n- 役割を先に書いた\n  理由: 出力の形が決まる\n- 例を1つ添えた\n  - 理由: 書式がそろう\n'
        text = self.EXAMPLE[:start] + points + self.EXAMPLE[end:]
        code, log = self.run_check(text.replace('```\n', '```\nTODO を残さない\n', 1))
        self.assertEqual(code, 0, log)
        code, log = self.run_check(text.replace('理由: 出力の形が決まる', '出力の形が決まる'))
        self.assertEqual((code, log.count('理由がない')), (1, 1), log)
        self.assertEqual(self.run_check(text + '\nTODO を残した\n')[0], 1)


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

    def test_code_keeps_its_brackets_and_svg_shows_emphasis(self):
        # C++ の [[nodiscard]] と {{1, 2}} が強調の記号として消え、SVG にはラベルの [[ ]] がそのまま出ていた
        from pptx import Presentation
        lines = ['std::array<int, 2> a{{1, 2}};', '[[nodiscard]] ErrorCode Set(int32_t v);']
        deck = self.build(f'code_block(c, 1, 3, 8, "抜粋", {lines!r})\nc.text(1, 5.5, 4, 0.4, "ここが[[上限]]の値", 14)\n'
                          'open("fig.svg", "w", encoding="utf-8").write(c.to_svg())')
        text = '\n'.join(x.text_frame.text for x in Presentation(str(deck)).slides[1].shapes if x.has_text_frame)
        for line in lines:
            self.assertIn(line, text.replace('\xa0', ' '))
        svg = (self.folder/'fig.svg').read_text(encoding='utf-8')
        self.assertIn('[[nodiscard]]', svg)
        self.assertNotIn('[[上限]]', svg)
        self.assertRegex(svg, r'font-weight="700">上限</tspan>')

    def test_face_or_picture_in_front_of_text_is_error(self):
        # 6平方インチを超える面と画像は、手前にあって文字を隠しても見ていなかった
        from PIL import Image
        Image.new('RGB', (40, 20), 'red').save(self.folder/'red.png')
        self.assertEqual(self.codes(self.build(
            'c.text(3, 3, 3, 0.4, "隠れる文字", 14)\nc.rect(2, 2.4, 6, 2.5, fill="panel", line="primary")')), [('ERROR', 'OVERLAP', 2)])
        self.assertEqual(self.codes(self.build(
            's.text(3, 3, 2, 0.4, "隠れる文字", size=14)\ns.image("red.png", 2.5, 2.4, 3, 1.6)')), [('ERROR', 'OVERLAP', 2)])
        self.assertEqual(self.codes(self.build(
            'c.rect(2, 2.4, 6, 2.5, fill="panel", line="primary")\nc.text(3, 3, 3, 0.4, "下敷きの上の文字", 14)')), [])

    def test_things_over_the_band_or_a_table_are_warned(self):
        body = ('s = frame("章", "帯のある見出し", band="要点の1文")\nc = Canvas("navy")\nc.rect(8, 5.4, 3, {h}, fill="panel", line="primary")\n'
                's.table(["項目", "値"], [["速さ", "10"], ["重さ", "20"]], area=(1, 2.4, 5, 1.8))\n')
        self.assertEqual(self.codes(self.build(body.format(h=0.7))), [])
        self.assertEqual(self.codes(self.build(body.format(h=1.1))), [('WARN', 'CROSS', 3)])
        self.assertEqual(self.codes(self.build(body.format(h=0.7) + 'c.line(0.8, 2.9, 7, 2.9, color="warn", lw=2)')), [('WARN', 'CROSS', 3)])

    def test_unreadable_text_and_missing_picture_are_warned(self):
        body = 'c.ellipse(4, 3.5, 2, 1, fill="FFFFFF", line="primary", text="見えない")'
        self.assertEqual(self.codes(self.build(body)), [('WARN', 'LOW_CONTRAST', 2)])
        self.assertEqual(self.codes(self.build('s.image("無い.png", 3, 3, 3, 1.6)')), [('WARN', 'NO_IMAGE', 2)])

    def test_diff_reports_theme_colors_comments_and_group_moves(self):
        # どれも「違いなし」になり、手直しと修正依頼に気づけなかった
        from pptx import Presentation
        from pptx.enum.dml import MSO_THEME_COLOR
        from pptx.opc.package import Part
        from pptx.opc.packuri import PackURI
        deck = self.build('for i in range(3):\n    c.rect(1 + i * 2.5, 3, 2.0, 0.9, fill="panel", line="primary", text=f"箱{i}", size=14)')
        hand = self.folder/'hand.pptx'
        diff = lambda: self.run_py(SLIDES/'scripts/diff_deck.py', deck, hand).stdout
        prs = Presentation(str(deck))
        slide = prs.slides[1]
        boxes = [x for x in slide.shapes if x.has_text_frame and x.text_frame.text.startswith('箱')]
        boxes[0].fill.solid()
        boxes[0].fill.fore_color.theme_color = MSO_THEME_COLOR.ACCENT_2
        ns = 'http://schemas.openxmlformats.org/presentationml/2006/main'
        note = Part(PackURI('/ppt/comments/comment1.xml'), 'application/vnd.openxmlformats-officedocument.presentationml.comments+xml',
                    prs.part.package, f'<p:cmLst xmlns:p="{ns}"><p:cm><p:text>数字を最新に直して</p:text></p:cm></p:cmLst>'.encode('utf-8'))
        slide.part.relate_to(note, 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments')
        prs.save(str(hand))
        out = diff()
        self.assertIn('テーマ:ACCENT_2', out)
        self.assertIn('COMMENT: 「数字を最新に直して」', out)
        prs = Presentation(str(deck))
        shapes = prs.slides[1].shapes
        group = shapes.add_group_shape([x for x in shapes if x.has_text_frame and x.text_frame.text.startswith('箱')])
        group.left += 914400
        prs.save(str(hand))
        self.assertRegex(diff(), r'件数: .*MOVED 3')

    def test_diff_matches_same_named_shapes_by_text(self):
        # 同じ名前の図形の1つを消すと、残りが1つずつずれて「文字の書き換え」に見えていた
        from pptx import Presentation
        deck = self.build('\n'.join(f's.text(1, {3 + i * .6}, 3, 0.4, "{t}つ目", size=14, name="T:plabel")' for i, t in enumerate('一二三四')))
        prs = Presentation(str(deck))
        gone = next(x for x in prs.slides[1].shapes if x.has_text_frame and x.text_frame.text == '二つ目')
        gone._element.getparent().remove(gone._element)
        hand = self.folder/'hand.pptx'
        prs.save(str(hand))
        out = self.run_py(SLIDES/'scripts/diff_deck.py', deck, hand).stdout
        self.assertIn('件数: SHAPE_DELETED 1', out)
        self.assertRegex(out, 'SHAPE_DELETED .*二つ目')

    def test_rebuild_while_open_stops_without_new_copies(self):
        # PowerPoint で開いたまま作り直すと Traceback で落ち、そのたびに同じ中身の kept-N が増えていた
        from pptx import Presentation
        body = 'c.rect(3, 3, 3.0, 0.9, fill="panel", line="primary", text="箱", size=14)'
        deck = self.build(body)
        prs = Presentation(str(deck))
        prs.slides[1].shapes[0].left += 914400
        prs.save(str(deck))
        deck.chmod(0o444)
        self.addCleanup(deck.chmod, 0o644)
        r = self.run_py(self.folder/'one.py')
        self.assertEqual(r.returncode, 1)
        self.assertIn('書き込めない', r.stderr)
        self.assertEqual(sorted(self.folder.glob('*.kept-*.pptx')), [])

    def test_rebuild_in_folder_outside_console_code_page(self):
        self.build('c.text(3, 3, 4, 0.4, "文字", 14)')
        there = self.folder/'A–B 資料 🚗'
        there.mkdir()
        body = self.file('A–B 資料 🚗/one.py', (self.folder/'one.py').read_text(encoding='utf-8').replace(str(self.folder), str(there)))
        r = subprocess.run([sys.executable, str(body)], capture_output=True, cwd=there, env=dict(self.ENV, PYTHONIOENCODING='cp932'))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((there/'deck.pptx').is_file())

    def test_json_goes_into_a_new_folder(self):
        deck = self.build('c.text(3, 3, 4, 0.4, "文字", 14)')
        for script, args in (('check_deck.py', (deck,)), ('diff_deck.py', (deck, deck))):
            out = self.folder/'new'/script/'result.json'
            self.assertEqual(self.run_py(SLIDES/'scripts'/script, *args, '--json', out).returncode, 0)
            self.assertTrue(out.is_file())

    @unittest.skipUnless(sys.platform == 'win32', 'Windows ではない')
    def test_powerpoint_never_opens_the_file_itself(self):
        # 同じファイルを開くと利用者の窓が返り、最後の Close で未保存の編集ごと閉じていた
        opened = []

        def fake(command, timeout, env=None):
            opened.append(env['RENDER_SRC'])
            self.assertTrue(Path(env['RENDER_SRC']).is_file())
            (Path(env['RENDER_DST'])/'p-01.png').write_bytes(b'png')
            return subprocess.CompletedProcess(command, 0, '', '')
        deck, tmp = self.file('deck.pptx', 'pptx'), self.folder/'tmp'
        tmp.mkdir()
        with patch.object(slide_render, '_run', fake), patch('shutil.which', return_value='powershell'):
            slide_render.via_powerpoint(str(deck), str(tmp), 80)
        self.assertEqual(len(opened), 1)
        self.assertNotEqual(Path(opened[0]), deck)


class PackSkillTests(TemporaryCase):
    PACK = ROOT/'tools/pack_skill.py'

    def skill(self, name, description='雛形をコピーする。「作って」で使う。'):
        return self.file('skills/%s/SKILL.md' % name, '---\nname: %s\ndescription: %s\n---\n本文\n' % (name, description)).parent

    def upload(self, **plan):
        self.file('desktop-skills/upload.json', json.dumps(plan))
        return run_py(self.PACK, '--upload', cwd=self.folder)

    def test_misspelled_target_does_not_delete_zips(self):
        self.skill('demo')
        plan = {'m365': ['demo'], 'claude-ai': ['demo'], 'gemini': ['demo'], 'chatgpt': ['demo']}
        self.assertEqual(self.upload(**plan).returncode, 0)
        kept = sorted(self.folder.glob('upload/*/*.zip'))
        self.assertEqual(len(kept), 4)
        r = self.upload(**{('gemni' if k == 'gemini' else k): v for k, v in plan.items()})
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertEqual(sorted(self.folder.glob('upload/*/*.zip')), kept)

    def test_order_in_zip_does_not_depend_on_the_os(self):
        d = self.skill('demo')
        for name in ('assets/SKILL.md.template', 'assets/node.md', 'assets/B.md', 'LICENSE', 'assets/a.md'):
            self.file('skills/demo/' + name, 'x')
        self.assertEqual(run_py(self.PACK, d, '-o', self.folder/'out').returncode, 0)
        self.assertEqual(zipfile.ZipFile(self.folder/'out/demo.zip').namelist(),
                         ['demo/SKILL.md', 'demo/assets/a.md', 'demo/assets/B.md', 'demo/assets/node.md',
                          'demo/assets/SKILL.md.template', 'demo/LICENSE'])

    def test_folded_description_is_measured_whole(self):
        d = self.skill('demo', 'あ' * 60 + '\n  ' + 'い' * 160)
        r = run_py(self.PACK, d, '-o', self.folder/'out')
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('221 文字', r.stdout)


# 時間のかかる順。先に始めると、並行で回したときに全体が早く終わる
HEAVY = ('PdfTests', 'SlideLayoutTests', 'DrawioTests', 'WordTests', 'StaticTriageTests', 'PowerPointTests', 'ExcelTests')


def run_parallel(jobs, names):
    """クラスごとに別プロセスで回す。1件も走らなかったクラスは失敗に数える。"""
    from concurrent.futures import ThreadPoolExecutor
    count = {k: unittest.defaultTestLoader.loadTestsFromTestCase(v).countTestCases() for k, v in globals().items()
             if isinstance(v, type) and issubclass(v, unittest.TestCase)}
    unknown = [n for n in names if not count.get(n)]
    if unknown:
        print('クラスが無い: ' + ', '.join(unknown))
        return 1
    todo = sorted(names or [k for k, n in count.items() if n], key=lambda k: HEAVY.index(k) if k in HEAVY else len(HEAVY))
    failed = ran = skipped = 0
    with ThreadPoolExecutor(jobs) as pool:
        for name, r in zip(todo, pool.map(lambda k: run_py(__file__, k), todo)):
            out = r.stdout + r.stderr
            done = re.search(r'Ran (\d+) tests? in ([\d.]+)s', out)
            skip = re.search(r'skipped=(\d+)', out)
            ok = r.returncode == 0 and done and int(done[1]) == count[name]
            failed += not ok
            ran += int(done[1]) if done else 0
            skipped += int(skip[1]) if skip else 0
            print('%s %-28s %3d 件 %6s 秒%s' % ('OK' if ok else 'NG', name, count[name], done[2] if done else '-', '  スキップ ' + skip[1] if skip else ''), flush=True)
            if not ok:
                print(out[-4000:])
    print('%d 件を実行（スキップ %d）。失敗したクラス %d' % (ran, skipped, failed))
    return 1 if failed else 0


if __name__ == '__main__':
    if '-j' in sys.argv:
        at = sys.argv.index('-j')
        sys.exit(run_parallel(int(sys.argv[at + 1]), sys.argv[1:at] + sys.argv[at + 2:]))
    unittest.main(verbosity=2)
