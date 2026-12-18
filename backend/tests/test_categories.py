"""Editorias Tecnologia e Tecnologia e IA aplicada ao RH: interseção (gate_all) e fronteiras, sem carregar modelos."""
import unittest

import numpy as np

from app.config import get_config
from app.engine.classify import Classifier


class FlatEmbedder:
    """Mesma similaridade semântica para todas as editorias: o léxico e as regras decidem."""

    def embed(self, texts):
        v = np.zeros((len(texts), 4), dtype=np.float32)
        v[:, 0] = 1
        return v


class TechCategoriesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = get_config()
        cls.clf = Classifier(cls.cfg, FlatEmbedder())
        cls.src = cls.cfg.sources["g1"]  # generalista, sem priors

    def cat(self, title):
        return self.clf.classify([title], [self.src])[0]

    def test_catalog_has_new_categories(self):
        self.assertIn("tecnologia", self.cfg.categories)
        self.assertEqual(self.cfg.categories["rh_tech"].name, "Tecnologia e IA aplicada ao RH")
        self.assertEqual(len(self.cfg.categories["rh_tech"].gate_all["groups"]), 2)

    def test_intersection_goes_to_rh_tech(self):
        self.assertEqual(self.cat("Empresas usam inteligência artificial no recrutamento de candidatos")["category"], "rh_tech")
        self.assertEqual(self.cat("HR tech startup brings people analytics to employee retention")["category"], "rh_tech")

    def test_tech_only_goes_to_tecnologia(self):
        self.assertEqual(self.cat("Nvidia lança novo chip de inteligência artificial para data centers")["category"], "tecnologia")
        # dados de funcionários vazados = cibersegurança, não RH tech
        self.assertEqual(self.cat("Ataque hacker expõe dados de funcionários da empresa")["category"], "tecnologia")
        # treinar modelos de IA não é capacitação de pessoas
        self.assertNotIn(self.cat("Investidor pede pausa no treinamento de IA")["category"], {"rh", "rh_tech"})

    def test_without_tech_term_rh_tech_is_penalized(self):
        r = self.cat("Empresas ampliam recrutamento e retenção de funcionários")
        self.assertEqual(r["category"], "rh")
        self.assertLess(r["scores"]["rh_tech"], r["scores"]["rh"])


if __name__ == "__main__":
    unittest.main()
