import unittest

from moneylog.output import HEADERS, build_months, fmt_amount, to_html, to_tsv
from moneylog.parser import CUSTOM, TAGS, UPPER, NameBook, NameDef, TagBook, TagDef, parse, proper_name


def entries(text, **kw):
    r = parse(text, **kw)
    return r, r.days[0].entries


class FormatTests(unittest.TestCase):
    """<amount>(<description> - <to whom / with> - <type>)"""

    def test_description_only(self):
        r, (e,) = entries("10/24/26:\n-15(fare camp 8 to town)")
        self.assertEqual(r.errors, [])
        self.assertEqual((e.amount, e.tag, e.description, e.whom, e.type), (-15, "Fare", "Camp 8 to Town", "", "Cash"))

    def test_all_parts(self):
        r, (e,) = entries("10/24/26:\n-5500(given half of rent (April) - patrick - online)")
        self.assertEqual(r.errors, [])
        self.assertEqual((e.tag, e.description, e.whom, e.type), ("Rent", "Given half of rent (April)", "Patrick", "Online"))

    def test_xxx_is_blank(self):
        r, (a, b) = entries("10/24/26:\n-320(red green peppers takeout - XXX - card)\n-5(candy - abee - xxx)")
        self.assertEqual(r.errors, [])
        self.assertEqual((a.whom, a.type), ("", "Card"))
        self.assertEqual((b.whom, b.type), ("Abee", "Cash"))

    def test_type_word_in_whom_slot_is_the_type(self):
        _, (e,) = entries("10/24/26:\n-320(red peppers - card)")
        self.assertEqual((e.whom, e.type), ("", "Card"))

    def test_gcash_means_online(self):
        _, (e,) = entries("10/24/26:\n-5700(her debt - akira - gcash)")
        self.assertEqual(e.type, "Online")

    def test_nested_parentheses(self):
        _, (e,) = entries("10/24/26:\n-15(Fare (Camp 8 to town))")
        self.assertEqual((e.tag, e.description), ("Fare", "Camp 8 to Town"))

    def test_unsigned_is_money_in(self):
        _, (e,) = entries("10/24/26:\n200(received - abee)")
        self.assertEqual(e.amount, 200)


class TagTests(unittest.TestCase):
    def tag(self, desc, amount="-1"):
        return parse(f"10/24/26:\n{amount}({desc})").days[0].entries[0].tag

    def test_required_rules(self):
        self.assertEqual(self.tag("pig out korean grill house mines view park branch dine-in"), "Food (Dine-in)")
        self.assertEqual(self.tag("red green peppers takeout"), "Food (Take-out)")
        self.assertEqual(self.tag("Fare (Camp 8 to town)"), "Fare")
        self.assertEqual(self.tag("something unusual"), "Misc")

    def test_other_rules_and_tag_names(self):
        self.assertEqual(self.tag("given half of rent (April)"), "Rent")
        self.assertEqual(self.tag("tricycle to SM"), "Fare")
        self.assertEqual(self.tag("health & welfare stuff"), "Health & Welfare")
        self.assertEqual(self.tag("salary", "500"), "Revenue")
        self.assertEqual(self.tag("salary advance"), "Misc")  # revenue words only count for money in

    def test_custom_tags_and_keywords(self):
        defs = [TagDef(t) for t in TAGS if t != "Rent"]
        defs.append(TagDef("Subscriptions", ["netflix", "spotify"]))
        defs[[d.name for d in defs].index("Grocery")].keywords = ["tiong san"]
        book = TagBook(defs)
        r = parse("10/24/26:\n-549(netflix premium - XXX - card)\n-99(yearly subscriptions)\n"
                  "-300(tiong san la trinidad)\n-5500(given half of rent (April))", tags=book)
        self.assertEqual([e.tag for e in r.days[0].entries], ["Subscriptions", "Subscriptions", "Grocery", "Misc"])

    def test_default_keywords_are_removed_from_description(self):
        r = parse("10/24/26:\n-500(BPI ATM withdrawal)\n-320(red green peppers takeout)\n-15(fare)\n"
                  "-485(chowking dine in)\n-200(withdraw - card)")
        self.assertEqual([(e.tag, e.description) for e in r.days[0].entries],
                         [("Withdraw", "BPI ATM"), ("Food (Take-out)", "Red green peppers"), ("Fare", "Fare"),
                          ("Food (Dine-in)", "Chowking"), ("Withdraw", "Withdraw")])

    def test_escaped_dash_is_kept(self):
        _, (a, b) = entries("10/24/26:\n-447(Grabfood Macsbox delivery (\\\\paid via GCash - 250th delivery\\\\))\n"
                            "-15(fare \\\\- town\\\\ //change \\\\-\\\\ 5// - \\\\abee - kevin\\\\ - card)")
        self.assertEqual((a.description, a.whom, a.issues),
                         ("Grabfood Macsbox delivery (paid via GCash - 250th delivery)", "", []))
        self.assertEqual((b.description, b.note, b.whom, b.type), ("- Town", "Change - 5", "Abee - Kevin", "Card"))
        _, (d,) = entries("10/24/26:\n-447(Grabfood Macsbox delivery (paid via GCash \\\\-\\\\ 250th delivery))")
        self.assertEqual((d.description, d.whom), ("Grabfood Macsbox delivery (paid via GCash - 250th delivery)", ""))
        _, (c,) = entries("10/24/26:\n-5(candy \\\\half)")
        self.assertTrue(any("closing" in m for m in c.issues))

    def test_strip_is_per_tag(self):
        for strip, want in ((False, "Netflix premium"), (True, "Premium")):
            book = TagBook([TagDef("Subscriptions", ["netflix"], strip)])
            _, (e,) = entries("10/24/26:\n-549(netflix premium)", tags=book)
            self.assertEqual((e.tag, e.description), ("Subscriptions", want))

    def test_misc_always_exists(self):
        self.assertIn("Misc", TagBook([TagDef("Fare")]).names)


class DittoTests(unittest.TestCase):
    def test_copies_previous_line(self):
        r, (a, b) = entries('10/26/26:\n-15(fare town to camp 8 - Abee)\n-30(fare camp 8 to village - ")')
        self.assertEqual(r.errors, [])
        self.assertEqual(b.whom, "Abee")

    def test_nothing_to_copy_is_a_problem(self):
        r, _ = entries('10/26/26:\n-15(fare town to camp 8)\n-30(fare camp 8 to village - "")')
        self.assertEqual(len(r.errors), 1)
        self.assertEqual(r.errors[0].line, 3)

    def test_looks_back_past_lines_without_whom(self):
        r, es = entries('10/26/26:\n-15(fare town to camp 8 - Abee)\n-30(barbeque)\n-60(soda)\n'
                        '-30(fare camp 8 to town - " - card)')
        self.assertEqual(r.errors, [])
        self.assertEqual((es[-1].whom, es[-1].type), ("Abee", "Card"))

    def test_does_not_cross_dates(self):
        r = parse('10/25/26:\n-15(fare - Abee)\n10/26/26:\n-30(fare - ")')
        self.assertEqual(len(r.errors), 1)
        self.assertIn("10/26/26", r.errors[0].message)


class ValidationTests(unittest.TestCase):
    def problems(self, line):
        return [p.message for p in parse("10/24/26:\n" + line).errors]

    def test_problems(self):
        self.assertTrue(any("Description is empty" in m for m in self.problems("-15()")))
        self.assertTrue(any("Description is empty" in m for m in self.problems("-15(XXX - abee)")))
        self.assertTrue(any("not a transaction type" in m for m in self.problems("-15(jeep - kevin - bitcoin)")))
        self.assertEqual(len(self.problems("-15(a - b - cash - d)")), 1)  # too many parts, reported once
        self.assertTrue(any("closing" in m for m in self.problems("-15(fare")))
        self.assertTrue(any("Not a money entry" in m for m in self.problems("went to the park")))
        self.assertTrue(any("* at the end" in m for m in self.problems("*went to the park")))

    def test_dates(self):
        r = parse("-5(fare)\n02/30/26:\n01/02/26:\n-5(fare)")
        self.assertEqual(len(r.errors), 2)


class CapitalizationTests(unittest.TestCase):
    def test_whom_is_a_proper_name(self):
        _, es = entries('10/24/26:\n-1(a - john)\n-1(b - sir jAmEs)\n-1(c - with sir dandan)\n-1(d - ")')
        self.assertEqual([e.whom for e in es], ["John", "Sir James", "Sir Dandan", "Sir Dandan"])

    def test_description_first_letter_only(self):
        _, (e,) = entries("10/24/26:\n-1(chowking savemore (Chinese Style chicken) for ME)")
        self.assertEqual(e.description, "Chowking savemore (Chinese Style chicken) for ME")

    def test_word_starting_with_a_digit_stays_lowercase(self):
        _, (e,) = entries("10/24/26:\n-1(x - 64th withdrawal)")
        self.assertEqual(e.whom, "64th Withdrawal")
        self.assertEqual(proper_name("64TH st"), "64th St")
        self.assertEqual(proper_name("(john)"), "(John)")

    def test_note_first_letter(self):
        r = parse("10/24/26:\n*did not receive change from KUYA*")
        self.assertEqual(r.days[0].notes[0].text, "Did not receive change from KUYA")


class ProperNameTests(unittest.TestCase):
    def test_builtins_fix_any_capitalization(self):
        r = parse("10/24/26:\n-15(fare cAmP 8 to TOWN - town)\n*walked around camp   8*")
        e = r.days[0].entries[0]
        self.assertEqual((e.description, e.whom), ("Camp 8 to Town", "Town"))
        self.assertEqual(r.days[0].notes[0].text, "Walked around Camp 8")

    def test_whole_words_only(self):
        self.assertEqual(NameBook().apply("downtown townhouse"), "downtown townhouse")

    def test_custom_and_longest_match_first(self):
        nb = NameBook([NameDef("Camp"), NameDef("Camp 8"), NameDef("This is A Location", CUSTOM, "This is a location")])
        self.assertEqual(nb.apply("camp 8 and camp 7"), "Camp 8 and Camp 7")
        self.assertEqual(nb.apply("to THIS IS A LOCATION"), "to This is a location")

    def test_capitalize_all(self):
        self.assertEqual(NameBook([NameDef("bpi atm", UPPER)]).apply("bpi atm withdrawal"), "BPI ATM withdrawal")


class InlineNoteTests(unittest.TestCase):
    def test_inline_log_wins_and_day_logs_fill_the_rest(self):
        r = parse("10/27/26:\n*non-input 1*\n*non-input 2*\n"
                  "+280(received //Received from Buyer of Bubba Keg of Abee's cashout in Room 203 last March 29. "
                  "Item was claimed on March 28 and was dropped//)\n"
                  "*non-input 3*\n-15(fare (camp 8 to town))\n+1080(received - Abee)")
        self.assertEqual(r.errors, [])
        rows = build_months(r.days)[0].rows
        self.assertEqual(rows[0][:2], [27, "280"])
        self.assertTrue(rows[0][5].startswith("Received from Buyer of Bubba Keg"))
        self.assertEqual([x[1] for x in rows], ["280", "-15", "1,080", "0"])
        self.assertEqual([x[5] for x in rows[1:]], ["Non-input 1", "Non-input 2", "Non-input 3"])
        self.assertEqual(rows[3], ["", "0", "0", "", "", "Non-input 3", ""])

    def test_inline_log_with_whom_and_type(self):
        r, (e,) = entries("10/27/26:\n+250(received //item - claimed at camp 8//- abee - gcash)")
        self.assertEqual(r.errors, [])
        self.assertEqual((e.description, e.note, e.whom, e.type), ("Received", "Item - claimed at Camp 8", "Abee", "Online"))

    def test_inline_log_is_optional(self):
        r, (a, b) = entries("10/27/26:\n-485(chowking dine-in - abee - card)\n-485(chowking dine-in //treat// - abee - card)")
        self.assertEqual(r.errors, [])
        for e in (a, b):
            self.assertEqual((e.description, e.whom, e.type), ("Chowking", "Abee", "Card"))
        self.assertEqual((a.note, b.note), ("", "Treat"))

    def test_unclosed_inline_log(self):
        r, (e,) = entries("10/27/26:\n-5(candy //forgot to close)")
        self.assertEqual(len(r.errors), 1)
        self.assertEqual(e.description, "Candy forgot to close")

    def test_logs_can_be_hidden(self):
        r = parse("10/27/26:\n-5(candy //a//)\n*b*")
        self.assertEqual([x[5] for x in build_months(r.days, include_notes=False)[0].rows], [""])


class OutputTests(unittest.TestCase):
    def test_headers_match_sheet(self):
        self.assertEqual(HEADERS[5], "NON-MONEY LOGS FOR THIS DAY (in bold)")

    def test_thousands(self):
        self.assertEqual([fmt_amount(x) for x in (2309, -45313, 1250.5, -15, 0, 1234567.25)],
                         ["2,309", "-45,313", "1,250.5", "-15", "0", "1,234,567.25"])

    def test_always_two_decimals(self):
        self.assertEqual([fmt_amount(x, True) for x in (-95, 100, 1250.5, 175.25, 0)],
                         ["-95.00", "100.00", "1,250.50", "175.25", "0.00"])
        r = parse("10/24/26:\n-95(candy)\n*log*\n*log 2*")
        self.assertEqual([x[1] for x in build_months(r.days, decimals=True)[0].rows], ["-95.00", "0"])

    def test_rows_and_note_rows(self):
        r = parse("10/24/26:\n*non input 1*\n-15(fare camp 8 to town)\n*non input 2*\n*non input 3*\n"
                  "10/25/26:\n-20(fare town to camp 8 - kevin)\n11/01/26:\n-5(candy)")
        months = build_months(r.days)
        self.assertEqual([m.label for m in months], ["October 2026", "November 2026"])
        self.assertEqual(months[0].rows, [
            [24, "-15", "Cash", "Fare", "Camp 8 to Town", "Non input 1", ""],
            ["", "0", "0", "", "", "Non input 2", ""],
            ["", "0", "0", "", "", "Non input 3", ""],
            [25, "-20", "Cash", "Fare", "Town to Camp 8", "", "Kevin"],
        ])
        self.assertEqual(to_tsv(months[0].rows).split("\r\n")[3], "25\t-20\tCash\tFare\tTown to Camp 8\t\tKevin")
        self.assertIn("font-weight:bold", to_html(months[0].rows))

    def test_quotes_cells_with_tabs_or_quotes(self):
        self.assertEqual(to_tsv([["a\tb", 'say "hi"']]), '"a\tb"\t"say ""hi"""')


if __name__ == "__main__":
    unittest.main()
