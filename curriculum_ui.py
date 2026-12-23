"""Teacher-facing curriculum names; workbook identifiers remain stable internally."""
import re
from collections import defaultdict


def clean_title(text):
    # Some sheets repeat the code in the activity name, e.g. C5 · C5. Cardboard Art.
    prefix = r'(?:[DPC]\d+\s*[.·:–—-]|(?:Activity\s*)?\d+\.\s*(?:\d+[a-z]?\s*[.:·–—-]?)?)'
    return re.sub(rf'^(?:{prefix}\s*)+', '', text.strip(), flags=re.I).strip()


def clean_objective(text):
    return re.sub(r'^C[A-Z.]+\d+(?:[.-]\d+)?(?:\.\s*|\s+)', '', text.strip())


def prepare_curriculum(records):
    numbering = defaultdict(dict)
    result = []
    for original in records:
        topic = dict(original)
        name = clean_title(topic['title'])
        group = (topic['grade'], topic['subject'], topic['unit'])
        numbers = numbering[group]
        normalized = ' '.join(name.casefold().split())
        if normalized not in numbers:
            numbers[normalized] = len(numbers) + 1
        topic['original_title'] = topic['title']
        topic['name'] = name
        topic['number'] = numbers[normalized]
        topic['title'] = f"{topic['number']}. {name}"
        topic['objectives'] = [dict(o, text=clean_objective(o['text'])) for o in topic['objectives']]
        result.append(topic)
    return result


def report_title(topic):
    return f"{topic['unit']} · {topic['title']}"
