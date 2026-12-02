import json

import pytest

from utm_check.cli import main, read_urls
from utm_check.core import check_url, consistency_report, fix_url, medium_is_known

GOOD = "https://example.com/page?utm_source=google&utm_medium=cpc&utm_campaign=spring_sale"


def codes(url, **kw):
    return {i.code for i in check_url(url, **kw)}


def test_clean_url_has_no_issues():
    assert check_url(GOOD) == []


def test_missing_required_and_custom_require():
    assert "missing" in codes("https://example.com/?utm_source=google&utm_medium=cpc")
    assert "missing" in codes("https://example.com/?utm_source=google&utm_medium=cpc&utm_campaign=")
    url = GOOD + "&utm_content=banner"
    assert "missing" in codes(url, require=("utm_source", "utm_term"))
    assert codes(url, require=("utm_source",)) == set()


def test_uppercase_values_are_warned():
    issues = check_url("https://example.com/?utm_source=Facebook&utm_medium=social&utm_campaign=x")
    assert [(i.level, i.code) for i in issues] == [("warning", "uppercase")]


def test_spaces_and_unencoded_characters():
    c = codes("https://example.com/?utm_source=google&utm_medium=cpc&utm_campaign=spring sale")
    assert "space" in c
    c = codes("https://example.com/?utm_source=google&utm_medium=cpc&utm_campaign=a|b%zz")
    assert {"unencoded", "bad-percent"} <= c


def test_duplicate_parameters():
    assert "duplicate" in codes(GOOD + "&utm_source=bing")


def test_unknown_utm_key_suggests_fix():
    issues = check_url("https://example.com/?utm_source=g&utm_medium=cpc&utm_campain=x")
    msgs = [i.message for i in issues if i.code == "unknown-utm"]
    assert msgs and "utm_campaign" in msgs[0]


def test_medium_against_ga4_channels():
    assert medium_is_known("cpc") and medium_is_known("paid_social") and medium_is_known("Email")
    assert not medium_is_known("facebook")
    assert "medium" in codes("https://example.com/?utm_source=fb&utm_medium=facebook&utm_campaign=x")
    assert "medium" not in codes("https://example.com/?utm_source=fb&utm_medium=influencer&utm_campaign=x",
                                 extra_mediums=frozenset({"influencer"}))


def test_fragment_before_query_is_detected_and_fixed():
    url = "https://example.com/page#pricing?utm_source=google&utm_medium=cpc&utm_campaign=x"
    assert "fragment-before-query" in codes(url)
    assert "missing" not in codes(url)  # params are still parsed
    assert fix_url(url) == "https://example.com/page?utm_source=google&utm_medium=cpc&utm_campaign=x#pricing"


def test_hardcoded_click_ids():
    assert "click-id" in codes(GOOD + "&gclid=abc123")
    assert "click-id" in codes(GOOD + "&fbclid=XyZ")


def test_fix_url_lowercases_trims_and_dedupes():
    url = " https://example.com/?UTM_Source=Facebook&utm_medium=Social&utm_campaign=%20Spring+Sale%20&utm_source=fb&gclid=1&ref=AbC "
    fixed = fix_url(url)
    assert fixed == ("https://example.com/?utm_source=facebook&utm_medium=social"
                     "&utm_campaign=spring%20sale&ref=AbC")
    assert check_url(fixed) == []


def test_fix_url_corrects_obvious_key_typos():
    assert fix_url("https://a.com/?utm_source=x&utm_medium=cpc&utm_campain=y") == \
        "https://a.com/?utm_source=x&utm_medium=cpc&utm_campaign=y"
    # do not rename when the correct key already exists (it would create a duplicate)
    assert "utm_campain" in fix_url("https://a.com/?utm_campaign=a&utm_campain=b")


def test_consistency_report_groups_source_variants():
    urls = [
        "https://a.com/?utm_source=Facebook&utm_medium=social&utm_campaign=x",
        "https://a.com/?utm_source=facebook&utm_medium=social&utm_campaign=x",
        "https://a.com/?utm_source=fb&utm_medium=social&utm_campaign=x",
        "https://a.com/?utm_source=google&utm_medium=cpc&utm_campaign=x",
    ]
    rep = consistency_report(urls)
    assert list(rep) == ["utm_source"]
    assert rep["utm_source"][0]["canonical"] == "facebook"
    assert set(rep["utm_source"][0]["variants"]) == {"Facebook", "facebook", "fb"}


def test_read_urls_text_and_csv_autodetect():
    text = "# comment\n\nhttps://a.com/?utm_source=x\nhttps://b.com/\n"
    assert read_urls(text) == [(3, "https://a.com/?utm_source=x"), (4, "https://b.com/")]
    csv_text = 'Campaign,Final URL\nBrand,"https://a.com/?utm_source=x,y"\nEmpty,\n'
    assert read_urls(csv_text) == [(2, "https://a.com/?utm_source=x,y")]
    with pytest.raises(ValueError):
        read_urls("name,other\na,b\n")


def test_cli_exit_codes_json_and_fix(tmp_path, capsys):
    good = tmp_path / "good.txt"
    good.write_text(GOOD + "\n")
    assert main([str(good)]) == 0

    bad = tmp_path / "bad.csv"
    bad.write_text("link\nhttps://a.com/?utm_source=Google&utm_medium=cpc\n")
    out = tmp_path / "fixed.txt"
    capsys.readouterr()
    assert main([str(bad), "--json", "--fix", str(out)]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["summary"]["errors"] == 1 and data["summary"]["warnings"] == 1
    assert out.read_text() == "https://a.com/?utm_source=google&utm_medium=cpc\n"


def test_cli_strict_fails_on_warnings(tmp_path, capsys):
    f = tmp_path / "u.txt"
    f.write_text(GOOD.replace("google", "Google") + "\n")
    assert main([str(f)]) == 0
    assert main([str(f), "--strict"]) == 1
    assert "uppercase" in capsys.readouterr().out
