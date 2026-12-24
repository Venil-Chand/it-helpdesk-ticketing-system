"""
Browser tests for the website, in headless Chromium.

    python -m unittest discover -s website/tools -p "test_site_browser.py" -v

The site is served from website/public by preview.py, under the same
/it-helpdesk-ticketing-system/ path GitHub Pages uses, on a random port of
127.0.0.1. Every request the page makes to anywhere else is blocked and
fails the test. Needs Playwright with Chromium (e2e/requirements.txt).
"""

import re
import sys
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))

import preview  # noqa: E402

WIDTHS = (320, 360, 390, 768, 1024, 1280, 1440)
NAV_SECTIONS = ("features", "showcase", "screenshots", "get-it")


class SiteBrowserTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.server, cls.url = preview.serve(port=0, quiet=True)
        cls.origin = "{0.scheme}://{0.netloc}".format(urlsplit(cls.url))
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def open(self, path="", width=1280, height=900, **context_options):
        """A fresh page with problem tracking; returns the page."""
        context = self.browser.new_context(
            viewport={"width": width, "height": height}, **context_options)
        self.addCleanup(context.close)
        page = context.new_page()
        self.errors = []
        self.outside = []

        def guard(route):
            if route.request.url.startswith(self.origin):
                route.continue_()
            else:
                self.outside.append(route.request.url)
                route.abort()

        page.route("**/*", guard)
        page.on("pageerror", lambda error: self.errors.append(str(error)))
        page.on("console", lambda msg: msg.type == "error" and self.errors.append(msg.text))
        page.on("requestfailed", lambda req: self.errors.append("failed: " + req.url))
        page.goto(self.url + path)
        page.wait_for_load_state("load")
        return page

    def assert_clean(self):
        self.assertEqual(self.outside, [], "requests outside the site")
        self.assertEqual(self.errors, [], "console errors or failed requests")

    def sim(self, page):
        return page.locator("[data-sim-panel]")

    def role_tab(self, page, role):
        return page.locator("[data-sim-roles]").get_by_role("tab", name=re.compile("^" + role))

    # ---------- the page ----------

    def test_home_page_loads_with_no_errors_and_no_outside_requests(self):
        page = self.open()
        expect(page).to_have_title(re.compile("IT Helpdesk"))
        expect(page.locator("h1")).to_have_text("Every IT request on the clock and on the record.")
        page.mouse.wheel(0, 20000)
        page.wait_for_timeout(300)
        self.assert_clean()

    def test_every_image_loads(self):
        page = self.open()
        page.evaluate("document.querySelectorAll('img').forEach(i => i.loading = 'eager')")
        page.wait_for_function("[...document.images].every(i => i.complete)")
        broken = page.evaluate("[...document.images].filter(i => !i.naturalWidth).map(i => i.src)")
        self.assertEqual(broken, [])
        self.assertEqual(page.locator("img").count(), 6)
        self.assert_clean()

    def test_no_sideways_scrolling_at_any_width(self):
        for width in WIDTHS:
            with self.subTest(width=width):
                page = self.open(width=width, height=800)
                overflow = page.evaluate(
                    "document.documentElement.scrollWidth - document.documentElement.clientWidth")
                self.assertLessEqual(overflow, 0)

    def test_showcase_views_fit_a_phone(self):
        page = self.open(width=360, height=800)
        panel = self.sim(page)
        panel.get_by_role("button", name=re.compile("VPN disconnects")).click()
        for role, view in (("Technician", "Dashboard"), ("Administrator", "Users"),
                           ("Administrator", "Audit log"), ("Employee", "Inbox")):
            self.role_tab(page, role).click()
            panel.get_by_role("navigation").get_by_role("button", name=re.compile(view)).click()
            overflow = page.evaluate(
                "document.documentElement.scrollWidth - document.documentElement.clientWidth")
            self.assertLessEqual(overflow, 0, f"{role} {view}")

    def test_menu_links_reach_their_sections(self):
        page = self.open(width=1280)
        for section in NAV_SECTIONS:
            page.locator(f'.nav-list a[href="#{section}"]').click()
            target = page.locator(f"#{section}")
            expect(target).to_be_in_viewport()
            self.assertTrue(page.url.endswith(f"#{section}"))

    def test_phone_menu_opens_and_closes_with_the_keyboard(self):
        page = self.open(width=390, height=800)
        toggle = page.get_by_role("button", name="Menu")
        expect(toggle).to_have_attribute("aria-expanded", "false")
        expect(page.locator("#nav-list")).to_be_hidden()
        toggle.focus()
        page.keyboard.press("Enter")
        expect(toggle).to_have_attribute("aria-expanded", "true")
        expect(page.locator("#nav-list")).to_be_visible()
        page.keyboard.press("Escape")
        expect(toggle).to_have_attribute("aria-expanded", "false")
        expect(toggle).to_be_focused()
        toggle.click()
        page.locator('#nav-list a[href="#get-it"]').click()
        expect(toggle).to_have_attribute("aria-expanded", "false")
        expect(page.locator("#get-it")).to_be_in_viewport()

    def test_skip_link_is_the_first_stop_and_moves_to_the_content(self):
        page = self.open()
        page.keyboard.press("Tab")
        skip = page.get_by_role("link", name="Skip to content")
        expect(skip).to_be_focused()
        expect(skip).to_be_in_viewport()
        page.keyboard.press("Enter")
        expect(page.locator("main")).to_be_focused()

    def test_keyboard_focus_is_visible(self):
        page = self.open()
        page.keyboard.press("Tab")
        page.keyboard.press("Tab")
        width = page.evaluate("parseFloat(getComputedStyle(document.activeElement).outlineWidth)")
        self.assertGreaterEqual(width, 2)

    def test_theme_switch_is_remembered(self):
        page = self.open(color_scheme="light")
        toggle = page.get_by_role("button", name="Dark theme")
        expect(toggle).to_have_attribute("aria-pressed", "false")
        light = page.evaluate("getComputedStyle(document.body).backgroundColor")
        toggle.click()
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        expect(toggle).to_have_attribute("aria-pressed", "true")
        dark = page.evaluate("getComputedStyle(document.body).backgroundColor")
        self.assertNotEqual(light, dark)
        page.reload()
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        self.assertEqual(page.evaluate("getComputedStyle(document.body).backgroundColor"), dark)

    def test_dark_system_setting_is_followed(self):
        page = self.open(color_scheme="dark")
        self.assertEqual(page.evaluate("getComputedStyle(document.body).backgroundColor"),
                         "rgb(15, 21, 40)")
        toggle = page.get_by_role("button", name="Dark theme")
        expect(toggle).to_have_attribute("aria-pressed", "true")

    def test_reduced_motion_turns_off_the_page_load_movement(self):
        page = self.open(reduced_motion="reduce")
        name = page.evaluate(
            "getComputedStyle(document.querySelector('.wo-sheet-tech')).animationName")
        self.assertEqual(name, "none")

    def test_hero_clock_counts_down_and_pauses(self):
        page = self.open()
        timer = page.locator("[data-hero-timer]")
        first = timer.text_content()
        page.wait_for_timeout(1300)
        self.assertNotEqual(timer.text_content(), first)
        pause = page.get_by_role("button", name="Pause clock")
        pause.click()
        expect(pause).to_have_attribute("aria-pressed", "true")
        paused = timer.text_content()
        page.wait_for_timeout(1300)
        self.assertEqual(timer.text_content(), paused)

    def test_screenshot_tabs(self):
        page = self.open()
        tabs = page.locator("#screenshots").get_by_role("tab")
        self.assertEqual(tabs.count(), 6)
        expect(page.locator("#shot-technician")).to_be_visible()
        page.get_by_role("tab", name="Audit log").click()
        expect(page.locator("#shot-audit")).to_be_visible()
        expect(page.locator("#shot-technician")).to_be_hidden()
        page.keyboard.press("ArrowDown")
        expect(page.get_by_role("tab", name="On a phone")).to_be_focused()
        expect(page.locator("#shot-phone")).to_be_visible()

    def test_get_it_links_to_the_release_the_guides_and_the_source(self):
        page = self.open()
        links = page.locator("#get-it .link-grid a")
        self.assertEqual(links.count(), 4)
        repo = "https://github.com/Venil-Chand/it-helpdesk-ticketing-system"
        self.assertEqual([links.nth(i).get_attribute("href") for i in range(4)], [
            repo + "/releases/tag/v1.0.1",
            repo + "/blob/main/docs/INSTALLATION.md",
            repo + "/blob/main/docs/PUBLIC_DEMO.md#try-it-on-your-own-computer",
            repo,
        ])

    def test_missing_page_gets_the_404_page(self):
        context = self.browser.new_context()
        self.addCleanup(context.close)
        page = context.new_page()
        response = page.goto(self.url + "no/such/page")
        self.assertEqual(response.status, 404)
        expect(page.locator("h1")).to_have_text("This page does not exist")
        page.get_by_role("link", name="Go to the home page").click()
        expect(page.locator("h1")).to_have_text("Every IT request on the clock and on the record.")

    def test_without_javascript_everything_is_still_readable(self):
        page = self.open(java_script_enabled=False)
        for shot in ("technician", "ticket", "employee", "inbox", "audit", "phone"):
            expect(page.locator(f"#shot-{shot}")).to_be_visible()
        expect(page.locator(".sim-nojs")).to_be_visible()
        expect(page.locator('.nav-list a[href="#get-it"]')).to_be_visible()

    # ---------- the showcase ----------

    def test_showcase_is_labelled_as_a_simulation(self):
        page = self.open()
        expect(page.locator(".sim-notice")).to_contain_text(
            "This is a simulation, not the real helpdesk.")
        tabs = page.locator("[data-sim-roles]").get_by_role("tab")
        self.assertEqual(tabs.count(), 3)
        expect(tabs.first).to_have_attribute("aria-selected", "true")
        expect(self.sim(page)).to_contain_text("Signed in as jordan.lee")

    def test_role_tabs_work_with_arrow_keys(self):
        page = self.open()
        self.role_tab(page, "Employee").focus()
        page.keyboard.press("ArrowRight")
        technician = self.role_tab(page, "Technician")
        expect(technician).to_be_focused()
        expect(technician).to_have_attribute("aria-selected", "true")
        expect(self.sim(page)).to_contain_text("Signed in as sam.tech")
        page.keyboard.press("End")
        expect(self.sim(page)).to_contain_text("Signed in as demo.admin")

    def test_employee_sees_only_their_own_tickets(self):
        page = self.open()
        panel = self.sim(page)
        expect(panel.get_by_role("heading", name="My tickets")).to_be_visible()
        rows = panel.locator(".t-row")
        self.assertEqual(rows.count(), 4)
        expect(panel).not_to_contain_text("Laptop will not start")

    def test_new_ticket_needs_a_title_and_a_description(self):
        page = self.open()
        panel = self.sim(page)
        panel.get_by_role("button", name="New ticket").first.click()
        panel.get_by_role("button", name="Raise ticket").click()
        title = panel.get_by_label("Title")
        expect(title).to_have_attribute("aria-invalid", "true")
        expect(title).to_be_focused()
        expect(panel).to_contain_text("Enter a title.")
        expect(panel).to_contain_text("Enter a description.")

    def test_full_ticket_journey_across_the_three_roles(self):
        page = self.open()
        panel = self.sim(page)

        # Employee raises a ticket
        panel.get_by_role("button", name="New ticket").first.click()
        panel.get_by_label("Title").fill("Keyboard missing keys")
        panel.get_by_label("Description").fill("The Q and W keys do not work.")
        panel.get_by_label("Priority").select_option("High")
        panel.get_by_role("button", name="Raise ticket").click()
        expect(panel.get_by_role("heading", name="#15 Keyboard missing keys")).to_be_focused()
        expect(panel.locator(".flash")).to_contain_text("Ticket #15 raised.")
        expect(panel.locator(".facts-list")).to_contain_text("Within SLA")
        panel.get_by_role("navigation").get_by_role("button", name=re.compile("Inbox")).click()
        expect(panel.locator(".mail").first).to_contain_text(
            "[IT Helpdesk] [SIMULATED] Ticket #15 created")
        expect(panel.locator(".mail").first).to_contain_text("To: jordan.lee@example.com")

        # Technician assigns it to themselves and replies: the clock stops
        self.role_tab(page, "Technician").click()
        panel.get_by_role("button", name=re.compile("#15 Keyboard missing keys")).click()
        panel.get_by_label("Status").select_option("In Progress")
        panel.get_by_label("Assign to").select_option("sam.tech")
        panel.get_by_role("button", name="Save changes").click()
        expect(panel.locator(".flash")).to_contain_text("Ticket #15 updated.")
        expect(panel.locator(".history")).to_contain_text(
            "Technician sam.tech assigned this ticket to sam.tech.")
        panel.get_by_label("Add a note").fill("A replacement keyboard is on its way.")
        panel.get_by_role("button", name="Add note").click()
        expect(panel.locator(".flash")).to_contain_text("the response clock stopped: SLA met")
        expect(panel.locator(".facts-list")).to_contain_text("Met")

        # Employee reads the reply in the simulated inbox
        self.role_tab(page, "Employee").click()
        inbox = panel.get_by_role("navigation").get_by_role("button", name=re.compile("Inbox"))
        expect(inbox).to_contain_text("1 new message")
        inbox.click()
        expect(panel.locator(".mail").first).to_contain_text("New reply from support on ticket #15")
        expect(panel.locator(".mail").first).to_contain_text(
            "Support staff member sam.tech replied on your ticket #15.")

        # Administrator: accounts and the audit log
        self.role_tab(page, "Administrator").click()
        panel.get_by_role("navigation").get_by_role("button", name="Users").click()
        panel.get_by_label("Role for kim.contractor").select_option("user")
        kim = panel.get_by_role("row", name=re.compile("kim.contractor"))
        kim.get_by_role("button", name="Save role").click()
        expect(panel.locator(".flash")).to_contain_text("kim.contractor is now a user.")
        panel.get_by_role("navigation").get_by_role("button", name="Audit log").click()
        expect(panel.locator("tbody tr").first).to_contain_text("Role changed")
        expect(panel.locator("tbody tr").first).to_contain_text("technician → user")
        self.assert_clean()

    def test_a_status_change_keeps_an_assignee_who_is_no_longer_staff(self):
        page = self.open()
        panel = self.sim(page)
        self.role_tab(page, "Administrator").click()
        panel.get_by_role("navigation").get_by_role("button", name="Users").click()
        panel.get_by_label("Role for riley.tech").select_option("user")
        riley = panel.get_by_role("row", name=re.compile("riley.tech"))
        riley.get_by_role("button", name="Save role").click()
        panel.get_by_role("navigation").get_by_role("button", name="Dashboard").click()
        panel.get_by_role("button", name=re.compile("Outlook keeps asking")).click()
        panel.get_by_label("Status").select_option("In Progress")
        panel.get_by_role("button", name="Save changes").click()
        expect(panel.locator(".facts-list")).to_contain_text("In Progress")
        expect(panel.locator(".facts-list")).to_contain_text("riley.tech")

    def test_moving_the_clock_makes_a_ticket_overdue(self):
        page = self.open()
        panel = self.sim(page)
        self.role_tab(page, "Technician").click()
        row = panel.locator(".t-row", has_text="Laptop will not start")
        expect(row).to_contain_text("Due soon")
        panel.get_by_role("button", name="Move the clock 30 minutes").click()
        expect(panel.locator(".flash")).to_contain_text("#14 is now Overdue")
        expect(panel.locator(".t-row", has_text="Laptop will not start")).to_contain_text("Overdue")

    def test_reset_restores_the_starting_tickets(self):
        page = self.open()
        panel = self.sim(page)
        panel.get_by_role("button", name="New ticket").first.click()
        panel.get_by_label("Title").fill("Temporary")
        panel.get_by_label("Description").fill("To be reset.")
        panel.get_by_role("button", name="Raise ticket").click()
        panel.get_by_role("button", name="Reset").click()
        expect(panel.locator(".flash")).to_contain_text("reset")
        panel.get_by_role("navigation").get_by_role("button", name="Dashboard").click()
        expect(panel).not_to_contain_text("Temporary")

    def test_typed_text_is_shown_as_text_not_html(self):
        page = self.open()
        panel = self.sim(page)
        panel.get_by_role("button", name="New ticket").first.click()
        panel.get_by_label("Title").fill("<img src=x onerror=alert(1)>")
        panel.get_by_label("Description").fill("<b>bold?</b>")
        panel.get_by_role("button", name="Raise ticket").click()
        expect(panel.get_by_role("heading", name=re.compile("<img src=x"))).to_be_visible()
        self.assertEqual(panel.locator(".description b").count(), 0)
        self.assertEqual(panel.locator("img").count(), 0)
        self.assert_clean()


if __name__ == "__main__":
    unittest.main()
