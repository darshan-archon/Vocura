"""The words for family and friends, in English and Hindi, and the one name each is kept under."""
import re

RELATION = {
    "mother": "mother mom mum mummy maa ma amma मां माँ मम्मी माता",
    "father": "father dad daddy papa pita पिता पापा पिताजी",
    "grandmother": "grandmother grandma granny nani naniji dadi dadiji दादी नानी दादीजी नानीजी",
    "grandfather": "grandfather grandpa dada nana dadaji nanaji दादा नाना दादाजी नानाजी",
    "wife": "wife patni पत्नी", "husband": "husband pati पति",
    "son": "son beta bete betu बेटा बेटे", "daughter": "daughter beti बेटी बिटिया",
    "child": "child kid baby bachcha bacha बच्चा बच्चे",
    "brother": "brother bhai भाई", "sister": "sister behen bahen बहन",
    "uncle": "uncle chacha mama tau mausa fufa चाचा मामा मौसा फूफा ताऊ",
    "aunt": "aunt aunty chachi mami mausi masi bua बुआ चाची मामी मौसी",
    "friend": "friend dost दोस्त", "self": "me myself mujhe main मैं मुझे",
    "mother-in-law": "mother-in-law saas sasu saasu सास सासू", "father-in-law": "father-in-law sasur ससुर",
    "sister-in-law": "sister-in-law bhabhi bhabi nanad saali भाभी ननद साली",
    "brother-in-law": "brother-in-law jija jiju devar saala जीजा देवर साला",
    "nephew": "nephew bhatija bhanja भतीजा भांजा", "niece": "niece bhatiji bhanji भतीजी भांजी",
    "cousin": "cousin", "grandson": "grandson pota pota नाती पोता", "granddaughter": "granddaughter poti पोती नातिन",
}
PEOPLE = {w: k for k, words in RELATION.items() for w in words.split()}
PEOPLE.update({w.replace("-", " "): k for w, k in list(PEOPLE.items()) if "-" in w})
_REL = "|".join(re.escape(w).replace(r"\-", "[- ]") for w in sorted(
    (w for w in PEOPLE if PEOPLE[w] != "self" and " " not in w), key=len, reverse=True))
PERSON_RX = re.compile(rf"(?<![\wऀ-ॿ])(?:{_REL})(?![\wऀ-ॿ-])")


def person_of(word):
    word = (word or "").strip().lower()
    return PEOPLE.get(word) or PEOPLE.get(word.replace(" ", "-"), "")
