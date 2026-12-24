"""Tests for VariableResolver extra_vars (new profile tags)."""
import pytest
import fitz
from datetime import datetime

from src.core.stamp.variables import VariableResolver, BUILTIN_TAGS, EXTRA_TAGS, ALL_TAGS


class TestExtraVars:
    """Test the extra_vars parameter of VariableResolver."""

    def test_resolve_without_extra_vars(self):
        """Existing tags still work without extra_vars."""
        r = VariableResolver(
            filename="contract.pdf",
            timestamp=datetime(2025, 3, 15, 10, 30),
            extra_vars={"name": "Ion Popescu"},
        )
        assert r.resolve("{name}") == "Ion Popescu"
        assert r.resolve("{filename}") == "contract.pdf"
        assert r.resolve("{date}") == "15.03.2025"
        assert r.resolve("{time}") == "10:30"

    def test_resolve_with_extra_vars(self):
        """New profile tags resolve correctly."""
        extras = {
            "name": "Ion Popescu",
            "title": "Director",
            "organization": "SC Example SRL",
            "org": "SC Example SRL",
            "email": "ion@example.com",
            "reason": "Aprobare",
            "location": "București",
            "profile": "Ion Popescu",
        }
        r = VariableResolver(
            filename="test.pdf",
            extra_vars=extras,
        )
        assert r.resolve("{title}") == "Director"
        assert r.resolve("{organization}") == "SC Example SRL"
        assert r.resolve("{org}") == "SC Example SRL"
        assert r.resolve("{email}") == "ion@example.com"
        assert r.resolve("{reason}") == "Aprobare"
        assert r.resolve("{location}") == "București"
        assert r.resolve("{profile}") == "Ion Popescu"

    def test_extra_vars_mixed_with_builtin(self):
        """Extra vars work alongside builtin tags in same text."""
        r = VariableResolver(
            filename="factura.pdf",
            extra_vars={"name": "Ion Popescu", "title": "Director", "org": "Firma SRL"},
        )
        text = "Semnat de {name}, {title} - {org}, fișier: {filename}"
        result = r.resolve(text)
        assert result == "Semnat de Ion Popescu, Director - Firma SRL, fișier: factura.pdf"

    def test_extra_vars_empty_string(self):
        """Empty extra_vars values resolve to empty string."""
        r = VariableResolver(extra_vars={"title": "", "org": None})
        assert r.resolve("{title}") == ""
        assert r.resolve("{org}") == ""

    def test_extra_vars_none(self):
        """extra_vars=None works fine (no crash)."""
        r = VariableResolver(extra_vars=None)
        # Unknown tags are left as-is
        assert r.resolve("{title}") == "{title}"

    def test_tag_lists(self):
        """BUILTIN_TAGS, EXTRA_TAGS, ALL_TAGS are defined correctly."""
        assert "{filename}" in BUILTIN_TAGS
        assert "{date}" in BUILTIN_TAGS
        assert "{time}" in BUILTIN_TAGS
        assert "{title}" in EXTRA_TAGS
        assert "{organization}" in EXTRA_TAGS
        assert "{org}" in EXTRA_TAGS
        assert "{email}" in EXTRA_TAGS
        assert "{profile}" in EXTRA_TAGS
        assert len(ALL_TAGS) == len(BUILTIN_TAGS) + len(EXTRA_TAGS)


class TestConditionalRule:
    """Test ConditionalRule dataclass from signing_rules."""

    def test_matches_substring(self):
        from src.core.signing_rules import ConditionalRule
        rule = ConditionalRule(pattern="aviz", name_variants=["aviz"], enabled=True)
        assert rule.matches("AVIZ_001.pdf")
        assert rule.matches("document_aviz_final.pdf")
        assert not rule.matches("contract.pdf")

    def test_matches_name_variants_multiple(self):
        from src.core.signing_rules import ConditionalRule
        rule = ConditionalRule(pattern="aviz/raport", name_variants=["aviz", "raport"], enabled=True)
        assert rule.matches("AVIZ_001.pdf")
        assert rule.matches("raport_final.pdf")
        assert not rule.matches("contract.pdf")

    def test_matches_disabled(self):
        from src.core.signing_rules import ConditionalRule
        rule = ConditionalRule(pattern="aviz", name_variants=["aviz"], enabled=False)
        assert not rule.matches("AVIZ_001.pdf")

    def test_matches_no_variants(self):
        from src.core.signing_rules import ConditionalRule
        rule = ConditionalRule(pattern="aviz", enabled=True)
        # No name_variants or string_variants → never matches
        assert not rule.matches("AVIZ_001.pdf")

    def test_matches_multiline_pdf_string_variant(self, tmp_path):
        from src.core.signing_rules import ConditionalRule

        pdf_path = str(tmp_path / "multiline_condition.pdf")
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((90, 250), "Alpha Header", fontsize=10)
        page.insert_text((90, 270), "Beta Label", fontsize=10)
        doc.save(pdf_path)
        doc.close()

        rule = ConditionalRule(
            pattern="pdf text",
            string_variants=["Alpha Header\nBeta Label"],
            enabled=True,
        )

        assert rule.matches("contract.pdf", pdf_path=pdf_path)

    def test_to_dict_only_non_none(self):
        from src.core.signing_rules import ConditionalRule
        rule = ConditionalRule(
            pattern="aviz", priority=10, action="sign",
            use_auto_detect=True, auto_detect_side="bottom",
        )
        d = rule.to_dict()
        assert d["pattern"] == "aviz"
        assert d["priority"] == 10
        assert d["use_auto_detect"] is True
        assert d["auto_detect_side"] == "bottom"
        # None fields should NOT be in dict
        assert "fixed_anchor" not in d
        assert "stamp_name" not in d
        assert "scale" not in d

    def test_from_dict(self):
        from src.core.signing_rules import ConditionalRule
        data = {
            "id": "abc123",
            "pattern": "proces verbal",
            "priority": 5,
            "action": "sign",
            "use_auto_detect": True,
            "auto_detect_side": "right",
            "scale": 0.8,
        }
        rule = ConditionalRule.from_dict(data)
        assert rule.id == "abc123"
        assert rule.pattern == "proces verbal"
        assert rule.priority == 5
        assert rule.use_auto_detect is True
        assert rule.auto_detect_side == "right"
        assert rule.scale == 0.8
        assert rule.fixed_anchor is None  # not in data → default None

    def test_roundtrip(self):
        from src.core.signing_rules import ConditionalRule
        rule = ConditionalRule(
            pattern="factura", priority=3, action="skip", enabled=True,
        )
        d = rule.to_dict()
        rule2 = ConditionalRule.from_dict(d)
        assert rule2.pattern == rule.pattern
        assert rule2.priority == rule.priority
        assert rule2.action == rule.action


class TestFindMatchingConditionalRule:
    """Test find_matching_conditional_rule function."""

    def test_finds_best_match(self):
        from src.core.signing_rules import find_matching_conditional_rule
        rules = [
            {"pattern": "aviz", "name_variants": ["aviz"], "priority": 10, "action": "sign", "enabled": True},
            {"pattern": "proces verbal", "name_variants": ["proces verbal"], "priority": 5, "action": "sign", "enabled": True},
            {"pattern": "draft", "name_variants": ["draft"], "priority": 1, "action": "skip", "enabled": True},
        ]
        result = find_matching_conditional_rule("AVIZ_001.pdf", rules)
        assert result is not None
        assert result.pattern == "aviz"
        assert result.priority == 10

    def test_no_match(self):
        from src.core.signing_rules import find_matching_conditional_rule
        rules = [
            {"pattern": "aviz", "name_variants": ["aviz"], "priority": 10, "action": "sign", "enabled": True},
        ]
        result = find_matching_conditional_rule("contract.pdf", rules)
        assert result is None

    def test_priority_order(self):
        from src.core.signing_rules import find_matching_conditional_rule
        rules = [
            {"pattern": "doc", "name_variants": ["doc"], "priority": 1, "action": "sign", "enabled": True},
            {"pattern": "doc", "name_variants": ["doc"], "priority": 10, "action": "skip", "enabled": True},
        ]
        result = find_matching_conditional_rule("document.pdf", rules)
        assert result is not None
        assert result.priority == 10
        assert result.action == "skip"

    def test_skip_disabled(self):
        from src.core.signing_rules import find_matching_conditional_rule
        rules = [
            {"pattern": "aviz", "name_variants": ["aviz"], "priority": 10, "action": "sign", "enabled": False},
            {"pattern": "aviz", "name_variants": ["aviz"], "priority": 5, "action": "skip", "enabled": True},
        ]
        result = find_matching_conditional_rule("AVIZ_001.pdf", rules)
        assert result is not None
        assert result.priority == 5  # higher-priority one is disabled

    def test_empty_rules(self):
        from src.core.signing_rules import find_matching_conditional_rule
        result = find_matching_conditional_rule("any.pdf", [])
        assert result is None


class TestSigningTemplateConditionalRules:
    """Test conditional_rules field on SigningTemplate."""

    def test_default_empty(self):
        from src.core.template.templates import SigningTemplate
        t = SigningTemplate()
        assert t.conditional_rules == []
        assert t.text_match_mode == "any_full"
        assert t.text_occurrence_mode == "best"

    def test_roundtrip(self):
        from src.core.template.templates import SigningTemplate
        t = SigningTemplate(
            name="Test",
            text_match_mode="all_partial",
            text_occurrence_mode="all_valid",
            rotation=90,
            conditional_rules=[
                {"pattern": "aviz", "name_variants": ["aviz"], "priority": 10, "action": "sign",
                 "use_auto_detect": True, "auto_detect_side": "bottom"},
                {"pattern": "draft", "name_variants": ["draft"], "priority": 1, "action": "skip"},
            ],
        )
        d = t.to_dict()
        t2 = SigningTemplate.from_dict(d)
        assert t2.text_match_mode == "all_partial"
        assert t2.text_occurrence_mode == "all_valid"
        assert t2.rotation == 90
        assert len(t2.conditional_rules) == 2
        assert t2.conditional_rules[0]["pattern"] == "aviz"
        assert t2.conditional_rules[1]["action"] == "skip"


class TestSigningConfigExtraVariables:
    """Test extra_variables field on SigningConfig."""

    def test_default_empty(self):
        from src.core.stamp.model import SigningConfig
        sc = SigningConfig()
        assert sc.extra_variables == {}

    def test_with_values(self):
        from src.core.stamp.model import SigningConfig
        sc = SigningConfig(extra_variables={"title": "Director", "org": "Firma"})
        assert sc.extra_variables["title"] == "Director"
        assert sc.extra_variables["org"] == "Firma"
