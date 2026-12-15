#include "processor.h"
__declspec(dllexport) void run(float *x,int count,int speech,int amount,int batch) {
    Processor *p=init(speech);
    atomic_store(&p->amount,amount);
    for(int i=0;i<count;i+=batch) process(p,x+i,NULL,count-i<batch?count-i:batch);
    free(p);
}
