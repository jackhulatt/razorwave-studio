// SPDX-License-Identifier: GPL-2.0-or-later
// One 10 ms frame for framing plus 10-50 ms of lookahead, including
// RNNoise's one-frame analysis delay. The dry and wet paths stay aligned.
#include <math.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>
#include "rnnoise.h"

enum { FRAME=480, HISTORY=64, QUEUE=8 };
typedef struct {
    DenoiseState *state;
    _Atomic int mix, threshold, ahead, hold, fade, floor_db;
    float dry[QUEUE][FRAME], wet[QUEUE][FRAME], output[FRAME];
    float probability[HISTORY], gain;
    unsigned index, pos;
} Gate;

static int bound(int x, int lo, int hi) { return x<lo?lo:(x>hi?hi:x); }

static void configure(Gate *g,int mix,int threshold,int ahead,int hold,int fade,int floor_db) {
    atomic_store(&g->mix,bound(mix,0,100));
    atomic_store(&g->threshold,bound(threshold,0,100));
    atomic_store(&g->ahead,bound((ahead+5)/10,1,5));
    atomic_store(&g->hold,bound((hold+5)/10,0,25));
    atomic_store(&g->fade,bound((fade+5)/10,1,30));
    atomic_store(&g->floor_db,bound(floor_db,-100,0));
}

static Gate *gate_new(void) {
    Gate *g=calloc(1,sizeof(*g));
    if(!g) return NULL;
    g->state=rnnoise_create(NULL);
    if(!g->state){free(g);return NULL;}
    return g;
}
static void gate_free(Gate *g) {
    rnnoise_destroy(g->state);
    free(g);
}

// Distance to the closest detected speech on either side of the output sample.
static float envelope(Gate *g,int offset,int ahead,int hold,int fade,float threshold) {
    float e=0;
    if(threshold<=0) return 1;
    for(int j=0;j<=offset+hold+fade;j++){
        if(g->probability[j]<=threshold) continue;
        float a=j>=offset ? 1-(j-offset-hold)/(float)fade :
            (ahead-offset+j)/(ahead>=4?2.f:1.f);
        e=fmaxf(e,a);
        if(e>=1) return 1;
    }
    return .5f-.5f*cosf(3.14159265f*e);
}

static void analyse(Gate *g) {
    const unsigned n=g->index++;
    float input[FRAME];
    for(int i=0;i<FRAME;i++) input[i]=32768*g->dry[n%QUEUE][i];
    memmove(g->probability+1,g->probability,(HISTORY-1)*sizeof(float));
    g->probability[0]=rnnoise_process_frame(g->state,g->wet[(n-1)%QUEUE],input);
    int ahead=atomic_load(&g->ahead),hold=atomic_load(&g->hold),fade=atomic_load(&g->fade);
    int floor_db=atomic_load(&g->floor_db);
    float threshold=atomic_load(&g->threshold)*.01f;
    float mix=atomic_load(&g->mix)*.01f;
    float floor_gain=floor_db==-100?0:powf(10,floor_db*.05f);
    float end=envelope(g,ahead-1,ahead,hold,fade,threshold);
    end=floor_gain+(1-floor_gain)*end;
    int slot=(n-ahead)%QUEUE;
    for(int i=0;i<FRAME;i++){
        float level=g->gain+(end-g->gain)*(i/(float)FRAME);
        float signal=(1-mix)*g->dry[slot][i]+mix*g->wet[slot][i]/32768;
        g->output[i]=level*signal;
    }
    g->gain=end;
}
static void gate_audio(Gate *g,float *l,float *r,int count) {
    for(int i=0;i<count;i++){
        g->dry[g->index%QUEUE][g->pos]=r?.5f*(l[i]+r[i]):l[i];
        l[i]=g->output[g->pos];
        if(r) r[i]=l[i];
        if(++g->pos==FRAME){g->pos=0;analyse(g);}
    }
}
