"""Host smoke tests for pr3dev + #383. Run only on reviewed sources.
Requires Python 3 and clang++. No SDK, car, or private logs needed.
"""
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[1]
src = root / 'src'
plugin = (src / 'plugin/CPPlugin.cpp').read_text()
paths = (src / 'cic/cpl_paths.h').read_text()
install = root / 'installer/cpl_install.sh'
create = plugin[plugin.index('extern "C" void* cpl_create'):]
assert create.index('if (sh_guard_off())') < create.index('sh_add(app, ACTION_CONNECT')
assert 'if (sh_guard_off()) return 0;' in plugin[plugin.index('static int load_hmi('):].split('}',1)[0]
assert 'if (!sh_file_exists(CPL_XML) || sh_guard_off())' in plugin
assert 'sh_guard_good();' in create[create.index('cpl_destroy('):]
guard = plugin[plugin.index('enum { SH_GUARD_NOT_JUDGED'):plugin.index('/* ---------------- UI & PluginApp bridge')]
defines = '\n'.join(l for l in paths.splitlines() if l.startswith('#define CPL_START_'))
code = """
#include <unistd.h>
#include <stdio.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <assert.h>
#include <errno.h>
#define CPL_DIR "disk"
#define sh_clog_val(...) ((void)0)
#define sh_clog(...) ((void)0)
#define pthread_mutex_lock(x) ((void)0)
#define pthread_mutex_unlock(x) ((void)0)
long ms;
unsigned id;
long sh_mono_ms(){return ms;}
int sh_file_exists(const char* p){return access(p,0)==0;}
void auto_core_id(unsigned*c){c[0]=id;c[1]=0;c[2]=id;}
""" + defines + """
#include "cpl_start_guard.h"
""" + guard + """
int boot(){
    sh_guard_state=SH_GUARD_NOT_JUDGED;
    ms=0;
    return sh_guard_off();
}
int main(){
    assert(!boot() && sh_guard_state==SH_GUARD_NOT_JUDGED);
    assert(mkdir(CPL_DIR,0700)==0);
    ms=25000;
    assert(!sh_guard_off() && sh_file_exists(CPL_START_RUN));
    ms=84999; sh_guard_tick(); assert(sh_file_exists(CPL_START_RUN));
    ms=85000; sh_guard_tick(); assert(!sh_file_exists(CPL_START_RUN));
    for(int i=1;i<=7;i++) assert(boot()==(i==6));
    ++id; assert(!boot()); ++id; assert(boot()); assert(boot());
    assert(sh_file_exists(CPL_START_OFF));
    unlink(CPL_START_OFF); unlink(CPL_START_RUN);
    assert(!boot()); assert(truncate(CPL_START_RUN,2)==0);
    assert(!boot()); sh_guard_good();
    assert(mkdir(CPL_START_RUN_NEW,0700)==0);
    for(int i=0;i<7;i++){++id; assert(!boot());assert(!sh_file_exists(CPL_START_RUN));}
    assert(rmdir(CPL_START_RUN_NEW)==0);
    unsigned seed=383;
    int crashes=0,cuts=0;
    for(int i=0;i<10000;i++){
        bool off=crashes>=2 || cuts>=5;
        assert(boot()==off);
        if(off){
            if(crashes>=2)assert(unlink(CPL_START_OFF)==0);
            unlink(CPL_START_RUN); crashes=cuts=0; continue;
        }
        seed=1664525*seed+1013904223;
        switch(seed>>30){
          case 0: sh_guard_good(); crashes=cuts=0; break;
          case 1: ++id; ++crashes; break;
          default: ++cuts;
        }
    }
}
"""
with TemporaryDirectory() as tmp:
    def check(*args):
        run(args, cwd=tmp, check=True)
    check('clang++','-target','i386-unknown-none','-std=gnu++98','-I'+str(src/'cic'),
          '-fsyntax-only',str(src/'plugin/CPPlugin.cpp'))
    check('sh','-n',str(install))
    Path(tmp,'host.cpp').write_text(code)
    check('clang++','-std=gnu++98','-I'+str(src/'plugin'),'host.cpp','-o','host')
    check('./host')
    reset = install.read_text().split('cpl_guard_reset() {',1)[1].split('\n}',1)[0]
    check('sh','-ec','CDIR=disk\ncpl_guard_reset() {'+reset+'''
}
touch disk/start.run disk/start.run.new disk/start.off disk/keep
cpl_guard_reset
test "$CHANGED" = 1
test -f disk/keep
test ! -e disk/start.off
test ! -e disk/start.run
test ! -e disk/start.run.new
cpl_guard_reset
''')
print('PASS: 10000 starts, late disk, timeout, bad marker, failed writes, installer reset and syntax')
