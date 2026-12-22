"""Conservative source inventory. No execution or export of string contents."""
import ast
import csv
from pathlib import Path
from collections import defaultdict
import re

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
table = defaultdict(set)

class Paths(ast.NodeVisitor):
    def __init__(self,path):
        self.path = path.relative_to(ROOT).as_posix()
        self.location = []

    def add(self,kind,node):
        table[self.path,".".join(self.location) or "<module>",kind].add(node.lineno)

    def visit_FunctionDef(self,node):
        self.location.append(node.name)
        self.generic_visit(node)
        self.location.pop()

    visit_AsyncFunctionDef = visit_ClassDef = visit_FunctionDef

    def visit_Assign(self,node):
        if not self.location and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
            self.location.append(node.targets[0].id)
            self.visit(node.value)
            self.location.pop()
        else:
            self.generic_visit(node)

    def visit_JoinedStr(self,node):
        self.add("template",node)
        self.generic_visit(node)

    def visit_Constant(self,node):
        if isinstance(node.value,str) and node.value.strip():
            self.add("literal",node)

    def visit_Return(self,node):
        self.add("return",node)
        self.generic_visit(node)

    def visit_Call(self,node):
        name = getattr(node.func,"attr",getattr(node.func,"id",""))
        if name in {"draft","plan","propose","ask","chat","localize","read","public_read","say",
                    "reply_for","question","aside","recall","fallback","handoff","request_staff",
                    "compose","answer_question","search","match","fullmatch","finish","commit","receipt"}:
            self.add(name,node)
        self.generic_visit(node)

def main():
    for service in ("api","voice"):
        for path in sorted((ROOT/"services"/service).rglob("*.py")):
            if path.name.startswith(("test_","check_")) or any(p.startswith(".") for p in path.parts):
                continue
            Paths(path).visit(ast.parse(path.read_text(encoding="utf-8-sig")))
    api = ROOT/"services/api"
    for path in [api/"hindi_replies.txt",api/"common_questions.txt",*sorted((api/"knowledge").glob("*.json"))]:
        for i,line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(),1):
            if line.strip() and (path.suffix==".txt" or re.search(r'"passage"\s*:',line)):
                table[path.relative_to(ROOT).as_posix(),"<data>","catalogue"].add(i)
    with (HERE/"response_inventory.csv").open("w",encoding="utf8",newline="") as f:
        w = csv.writer(f,lineterminator="\n")
        w.writerow(["source","owner","type","lines"])
        for key,numbers in sorted(table.items()):
            w.writerow([*key," ".join(map(str,sorted(numbers)))])
    print(len(table),"groups",len({p for p,_,_ in table}),"files")

if __name__=="__main__":
    main()
