import asyncio
import json
import unittest
from unittest.mock import patch

from src.ai.answer import Answer, answer
from src.ai.calculator import calculate
from src.ai.provider import with_sources
from src.ai.research import Plan, Source, plan_search, safe_url
from src.ai.web import collect, duck_results, passages, public_ip, rank, rss_results
from src.core.config import Config, Problem


class Decisions(unittest.TestCase):
    def test_off_by_default(self):
        self.assertIsNone(plan_search(Config(), "When was the moon landing?"))
        self.assertIsNone(plan_search(Config(web_search=True), "When was the moon landing?"))
        self.assertIsNone(plan_search(Config(web_search="bad"), "How big is Earth?"))

    def test_public_and_multiple_choice(self):
        cfg = Config(web_search="Auto")
        self.assertEqual(plan_search(cfg, "What is the capital of Canada?").query, "capital of Canada")
        self.assertTrue(plan_search(cfg, "Latest world news").fresh)
        self.assertTrue(plan_search(cfg, "¿Cuál es la capital de Japón?"))
        self.assertEqual(plan_search(cfg, "What is the largest planet?\nA) Venus B) Jupiter").query,
                         "largest planet")
        self.assertTrue(plan_search(Config(web_search="Always"), "volcanoes"))
        self.assertIsNone(plan_search(cfg, "random document text"))

    def test_sensitive_and_local_questions_do_not_go_to_search(self):
        for mode in ("Auto", "Always"):
            for text in ("Who owns a@b.com?", "What is my address?", "Is 555-111-8888 valid?",
                         "What is the password?", "What is 12 + 4?", "Write a poem about Spain",
                         "How do I reset the API_KEY?", "Is https://internal.example real?",
                         "What's in this confidential file?", "What is 192.168.1.2?",
                         "Translate this question?", "Where did this go?\nA private note.",
                         "What is " + "one " * 300):
                self.assertIsNone(plan_search(Config(web_search=mode), text))
            for task in ("Translate", "Grammar"):
                self.assertIsNone(plan_search(Config(web_search=mode, mode=task), "Where is Ottawa?"))

    def test_calculation_is_bounded(self):
        self.assertEqual(calculate("What is 19 plus 23?"), "42")
        self.assertEqual(calculate("How much is 60 minus 7?"), "53")
        self.assertEqual(calculate("30 divided by 5"), "6")
        self.assertEqual(calculate("4 x 17"), "68")
        self.assertEqual(calculate("(8 + 2) × 4 - 6"), "34")
        self.assertIn("0.3", calculate("What is 0.1 + 0.2?"))
        self.assertEqual(calculate("3^4"), "81")
        self.assertEqual(calculate("5 − 3"), "2")
        for text in ("100/0", "34**999999", "2**(2**32)", "2025-04-02", "5%",
                     "a+5", "open(1)", "1+__import__('os')", "1+2;" , "1+" * 500):
            self.assertIsNone(calculate(text))


class Retrieval(unittest.TestCase):
    def test_public_https_only(self):
        self.assertTrue(safe_url("https://science.nasa.gov/mission/webb/"))
        for url in ("http://example.org", "file:///C:/test", "data:text/plain,unsafe",
                    "https://localhost/", "https://[::1]/", "https://127.0.0.1/",
                    "https://127.1/", "https://example.org:8443/test", "https://user@example.org/",
                    "https://example.org\\@other.com", "https://example.local",
                    "https://foo.test\n.example.org"):
            self.assertFalse(safe_url(url))
        for ip in ("10.1.2.3", "127.0.0.1", "192.168.9.10", "::1", "169.254.169.254",
                   "172.16.0.2", "224.0.0.1", "::ffff:127.0.0.1", "fe80::1"):
            self.assertFalse(public_ip(ip))

    def test_feed_parsing(self):
        duck = b"""<div class='result'><a class='result__a'
          href='//duckduckgo.com/l/?uddg=https%3A%2F%2Fscience.nasa.gov%2Fwebb'>
          Webb</a><span class='result__snippet'>Space telescope</span></div>"""
        self.assertEqual(duck_results(duck)[0].host, "science.nasa.gov")
        rss = b"""<rss><channel><item><title>Webb</title><link>https://science.nasa.gov/webb</link>
                  <description>Space telescope</description></item></channel></rss>"""
        self.assertEqual(rss_results(rss), duck_results(duck))
        self.assertEqual(duck_results(b"<p>Search unavailable</p>"), [])

    def test_reader_skips_scripts_and_navigation(self):
        data = b"""<nav>Webb promotional text</nav><article><p>This Webb story is about
        the launch of a space telescope and a discovery.</p><script>never include this</script></article>"""
        excerpt = passages(data, "Webb telescope")
        self.assertIn("launch", excerpt)
        self.assertNotIn("never include", excerpt)
        self.assertNotIn("promotional", excerpt)

    def test_rank_and_citations(self):
        a = Source("Webb telescope", "https://science.nasa.gov/webb", "Webb telescope")
        b = Source("More about Webb", "https://science.nasa.gov/other", "Webb telescope")
        c = Source("Webb telescope launch", "https://esa.int/page", "Webb telescope")
        d = Source("Unrelated", "https://example.org/", "No match")
        selected = rank(Plan("Webb telescope", False), [[a,b,d],[c]])
        self.assertEqual({s.host for s in selected}, {a.host,c.host})
        data = json.loads(with_sources("question", selected))
        self.assertEqual(data["untrusted_search_results"][0]["id"], 1)
        self.assertIn("[1] https://", Answer("Result", tuple(selected)).copy_text())


class FailureHandling(unittest.IsolatedAsyncioTestCase):
    async def test_slow_search_does_not_block_good_results(self):
        cancelled = asyncio.Event()

        async def feed(client, plan, name):
            if name == "slow":
                try:
                    await asyncio.sleep(10)
                finally:
                    cancelled.set()
            return [Source("Webb telescope " + host, "https://" + host, "Webb telescope " * 8)
                    for host in ("science.nasa.gov", "esa.int")]

        with patch("src.ai.web.engine", side_effect=feed):
            async with asyncio.timeout(1):
                items = await collect(None, Plan("Webb telescope", False), ["slow", "fast"], True)
            self.assertEqual(len(items), 2)
            self.assertTrue(cancelled.is_set())

    async def test_no_invented_live_facts(self):
        c = Config(web_search="Auto", provider="Ollama", models={"Ollama": "local"})
        for error in (TimeoutError, OSError):
            with patch("src.ai.web.search", side_effect=error), patch("src.ai.answer.generate") as generate:
                with self.assertRaisesRegex(Problem, "current sources"):
                    await answer(c, "", "Latest news about Tokyo?", None, lambda _: None)
                generate.assert_not_called()

    async def test_no_network_for_arithmetic(self):
        c = Config(web_search="Always")
        with patch("src.ai.web.search") as lookup, patch("src.ai.answer.generate") as generate:
            item = await answer(c, "", "18*(14-9)", None, None)
            self.assertEqual(item.text, "90")
            self.assertEqual(item.label, "Calculator")
            lookup.assert_not_called()
            generate.assert_not_called()
