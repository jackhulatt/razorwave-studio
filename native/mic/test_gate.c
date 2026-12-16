// SPDX-License-Identifier: GPL-2.0-or-later
#include "gate.h"
__declspec(dllexport) int render_gate(float *samples,int length,int *params,int batch) {
    Gate *g=gate_new();
    if(!g) return -1;
    configure(g,params[0],params[1],params[2],params[3],params[4],params[5]);
    for(int i=0;i<length;i+=batch)
        gate_audio(g,samples+i,NULL,length-i<batch?length-i:batch);
    int latency=(atomic_load(&g->ahead)+1)*FRAME;
    gate_free(g);
    return latency;
}
