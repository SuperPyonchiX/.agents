"""CSV を JSON に変換する。使い方: python convert.py in.csv out.json"""
import csv,json,sys
rows=list(csv.DictReader(open(sys.argv[1])))
json.dump(rows,open(sys.argv[2],"w"))
