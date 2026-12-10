"""Picking the title out of a bibliography line whose title is in title case.

``probable_title`` scored a segment as a title by its lowercase words and as
an author list by its capitalised ones. A title written in title case is all
capitalised words, so it scored like a list of names and the author list was
picked instead. The catalogue was then searched with the authors, found some
other paper or nothing, and a real reference was flagged.

Measured on the 1,119 lines the benchmark builds from the HALLMARK dev split
("Authors. Title. Venue, Year."): the title was picked in 714 before this
change and in 1,090 after. The 30 hand-written lines of the smoke set are
unchanged.
"""
from __future__ import annotations

import pytest

from research_companion.refcheck.parse import probable_title


@pytest.mark.parametrize("line, title", [
    ("Yi Xie, Zhuohang Li, Cong Shi, Jian Liu, Yingying Chen, Bo Yuan. "
     "Enabling Fast and Universal Audio Adversarial Attack Using Generative Model. AAAI, 2021.",
     "Enabling Fast and Universal Audio Adversarial Attack Using Generative Model"),
    ("Xingyu Zhao, Yuexuan An, Ning Xu, Jing Wang, Xin Geng. "
     "Imbalanced Label Distribution Learning. AAAI, 2023.",
     "Imbalanced Label Distribution Learning"),
    # Two authors joined by "and", no comma: "and" must not count as a
    # lowercase title word.
    ("Bahar Azari and Deniz Erdogmus. Circular Symmetric Correlation Layer. ICML, 2023.",
     "Circular Symmetric Correlation Layer"),
    # A title ending in capitals is still closed by its full stop.
    ("Yiming Li, Ziang Cao, Chen Feng. Egocentric Prediction of Action Target in 3D. CVPR, 2022.",
     "Egocentric Prediction of Action Target in 3D"),
    ("Duy Nguyen, Jiachen Yao, Julius Berner. Delivering Trustworthy AI through Formal XAI. AAAI, 2022.",
     "Delivering Trustworthy AI through Formal XAI"),
])
def test_a_title_in_title_case_is_picked_over_the_author_list(line, title):
    assert probable_title(line) == title


def test_an_initial_does_not_end_a_segment():
    line = "K. He, X. Zhang, S. Ren, and J. Sun. Deep residual learning for image recognition. In CVPR, 2016."
    assert probable_title(line) == "Deep residual learning for image recognition"


def test_a_question_mark_inside_a_title_does_not_split_it():
    line = ("Jasmijn Bastings, Wilker Aziz. Will You Find These Shortcuts? A Protocol for "
            "Evaluating the Faithfulness of Input Salience Methods. EMNLP, 2022.")
    assert probable_title(line) == ("Will You Find These Shortcuts? A Protocol for "
                                    "Evaluating the Faithfulness of Input Salience Methods")


def test_a_lowercase_title_is_still_picked_when_it_comes_first():
    # Some styles put the title first. Position is only a tie-breaker for a
    # segment with no lowercase word at all.
    line = "Long short-term memory. Sepp Hochreiter and Jurgen Schmidhuber. Neural computation, 1997"
    assert probable_title(line) == "Long short-term memory"


# A short author list ("P. Clark et al") has a single name-shaped word, so it
# scored exactly like a title in title case and, as the first segment, won the
# tie. The catalogue was then searched for "P. Clark et al" and three real,
# well-known papers in one draft came back "not found".
@pytest.mark.parametrize("line, title", [
    ("P. Clark et al. Think You Have Solved Question Answering? Try ARC. "
     "arXiv:1803.05457 , 2018.",
     "Think You Have Solved Question Answering? Try ARC"),
    ("D. Hendrycks et al. Measuring Massive Multitask Language Understanding. ICLR , 2021.",
     "Measuring Massive Multitask Language Understanding"),
    ("R. Zellers et al. HellaSwag: Can a Machine Really Finish Your Sentence? ACL , 2019.",
     "HellaSwag: Can a Machine Really Finish Your Sentence?"),
    ("A. Patel, S. Bhattamishra, N. Goyal. Are NLP Models Really Able to Solve Simple "
     "Math Word Problems? NAACL , 2021.",
     "Are NLP Models Really Able to Solve Simple Math Word Problems?"),
    ("R.-J. Zhu, Z. Wang, K. Hua, et al. Scaling Latent Reasoning via Looped Language "
     "Models. arXiv:2510.25741 , 2025.",
     "Scaling Latent Reasoning via Looped Language Models"),
])
def test_an_et_al_author_list_is_not_picked_as_the_title(line, title):
    assert probable_title(line) == title
