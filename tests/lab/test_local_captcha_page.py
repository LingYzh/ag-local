import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path


PAGE = Path(__file__).parents[2] / "v5_server" / "business" / "assets" / "local-captcha.html"
CHALLENGE = "b" * 32
CAPTCHA_ID = "a" * 32
VALID_QUERY = f"?captchaId={CAPTCHA_ID}&challenge={CHALLENGE}&success=true&lang=zh-cn"


NODE_HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const output = input.scenarios.map((scenario) => {
  const makeElement = (disabled = false) => ({
    disabled,
    textContent: '',
    dataset: {},
    listeners: {},
    addEventListener(name, callback) { this.listeners[name] = callback; }
  });
  const elements = {
    'continue': makeElement(true),
    'cancel': makeElement(),
    'status': makeElement()
  };
  const calls = { result: [], close: 0 };
  const window = { location: { search: scenario.query } };
  if (scenario.native) {
    window.unityPostMessage = (value) => {
      if (scenario.throwResult) throw new Error('synthetic failure');
      calls.result.push(value);
    };
  }
  if (scenario.closeNative) {
    window.unityPostMessageClose = () => {
      if (scenario.throwClose) throw new Error('synthetic failure');
      calls.close += 1;
    };
  }
  vm.runInNewContext(input.source, {
    window,
    document: { getElementById: (id) => elements[id] },
    URLSearchParams,
    Set
  });
  if (scenario.clickContinue) {
    elements['continue'].listeners.click.call(elements['continue']);
    elements['continue'].listeners.click.call(elements['continue']);
  }
  if (scenario.clickCancel) {
    elements.cancel.listeners.click.call(elements.cancel);
    elements.cancel.listeners.click.call(elements.cancel);
  }
  return {
    name: scenario.name,
    continueDisabled: elements['continue'].disabled,
    status: elements.status.textContent,
    kind: elements.status.dataset.kind,
    results: calls.result,
    closes: calls.close
  };
});
process.stdout.write(JSON.stringify(output));
"""


@unittest.skipUnless(shutil.which("node"), "Node.js is needed for the synthetic browser harness")
class LocalCaptchaPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        html = PAGE.read_text(encoding="utf-8-sig")
        match = re.search(r"<script>(.*?)</script>", html, re.DOTALL)
        if not match:
            raise AssertionError("local captcha page has no inline script")
        scenarios = [
            {"name": "preview", "query": "", "native": False, "clickContinue": True, "clickCancel": True},
            {"name": "valid", "query": VALID_QUERY, "native": True, "closeNative": True, "clickContinue": True, "clickCancel": True},
            {"name": "unknown", "query": VALID_QUERY + "&extra=value", "native": True, "clickContinue": True},
            {"name": "duplicate", "query": VALID_QUERY + "&challenge=" + CHALLENGE, "native": True, "clickContinue": True},
            {"name": "bad-success", "query": VALID_QUERY.replace("success=true", "success=false"), "native": True, "clickContinue": True},
            {"name": "bad-lang", "query": VALID_QUERY.replace("lang=zh-cn", "lang=en"), "native": True, "clickContinue": True},
            {"name": "too-long", "query": "?" + ("x" * 1024), "native": True, "clickContinue": True},
            {"name": "no-native", "query": VALID_QUERY, "native": False, "clickContinue": True},
            {"name": "throw-result", "query": VALID_QUERY, "native": True, "throwResult": True, "clickContinue": True},
            {"name": "close-without-native", "query": "", "native": False, "closeNative": False, "clickCancel": True},
        ]
        request = json.dumps({"source": match.group(1), "scenarios": scenarios})
        completed = subprocess.run(
            [shutil.which("node"), "-e", NODE_HARNESS],
            input=request,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=True,
        )
        cls.results = {item["name"]: item for item in json.loads(completed.stdout)}

    def test_preview_has_no_client_callback(self):
        result = self.results["preview"]
        self.assertTrue(result["continueDisabled"])
        self.assertEqual(result["status"], "本地测试页面，未连接客户端")
        self.assertEqual(result["results"], [])
        self.assertEqual(result["closes"], 0)

    def test_valid_query_sends_one_synthetic_geetest_result(self):
        result = self.results["valid"]
        self.assertTrue(result["continueDisabled"])
        self.assertEqual(len(result["results"]), 1)
        self.assertEqual(result["results"][0], {
            "geetest_challenge": CHALLENGE + "00",
            "geetest_validate": "0123456789abcdef0123456789abcdef",
            "geetest_seccode": "0123456789abcdef0123456789abcdef|jordan",
        })
        self.assertEqual(result["closes"], 1)

    def test_invalid_queries_never_send_results_or_echo_query_values(self):
        for name in ("unknown", "duplicate", "bad-success", "bad-lang", "too-long"):
            with self.subTest(name=name):
                result = self.results[name]
                self.assertTrue(result["continueDisabled"])
                self.assertEqual(result["kind"], "error")
                self.assertEqual(result["results"], [])
                self.assertNotIn(CAPTCHA_ID, result["status"])
                self.assertNotIn(CHALLENGE, result["status"])

    def test_missing_native_callback_keeps_preview_disabled(self):
        result = self.results["no-native"]
        self.assertTrue(result["continueDisabled"])
        self.assertEqual(result["status"], "本地测试页面，未连接客户端")
        self.assertEqual(result["results"], [])

    def test_native_exception_is_fixed_and_does_not_reenable_continue(self):
        result = self.results["throw-result"]
        self.assertTrue(result["continueDisabled"])
        self.assertEqual(result["status"], "发送失败，请关闭页面后重试。")
        self.assertEqual(result["results"], [])


if __name__ == "__main__":
    unittest.main()
