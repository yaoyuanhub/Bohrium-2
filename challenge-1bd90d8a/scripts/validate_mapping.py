import argparse,sys
import chart_tool as c
def main():
    p=argparse.ArgumentParser(description='Validate frozen source, scale, legend and sorted mapping links')
    p.add_argument('--version',action='version',version=c.VERSION)
    p.add_argument('mapping');p.add_argument('--strict',action='store_true');p.add_argument('--verify-source-hashes',action='store_true')
    a=p.parse_args()
    try:
        _,warnings=c.validate(c.read(a.mapping),hashes=a.verify_source_hashes)
        print('warnings',warnings);return int(a.strict and bool(warnings))
    except Exception as e:print('Rejected:',e,file=sys.stderr);return 1
if __name__=='__main__':sys.exit(main())
