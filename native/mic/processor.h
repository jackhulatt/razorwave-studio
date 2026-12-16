// SPDX-License-Identifier: GPL-2.0-or-later
// 48 kHz mono WOLA. Each stage delays by exactly 768 samples (16 ms).
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include <stdatomic.h>
#include "calibration.h"

enum { N=768, H=96, B=N/2+1 };
typedef struct { float r,i; } Complex;
typedef struct {
    int speech;
    _Atomic int amount;
    float in[N], out[N], window[N], cut[B], history[15];
    int pos;
    float x1,x2,y1,y2;
    Complex roots[N];
    int rev[256];
} Processor;

static float unit(float x) { return fminf(1,fmaxf(0,x)); }
static Complex mul(Complex a, Complex b) {
    return (Complex){a.r*b.r-a.i*b.i,a.i*b.r+a.r*b.i};
}
static Processor *init(int speech) {
    Processor *p=calloc(1,sizeof(*p));
    if (!p) return NULL;
    p->speech=speech;
    atomic_init(&p->amount,100);
    for(int i=0;i<N;i++){
        double angle=6.283185307179586*i/N;
        p->roots[i]=(Complex){cos(angle),-sin(angle)};
        p->window[i]=sin(angle*.5);
    }
    for(int i=1;i<256;i++) p->rev[i]=(p->rev[i/2]>>1)|((i&1)<<7);
    return p;
}

// Three interleaved radix-2 FFTs and one radix-3 pass. Inverse uses conjugation.
static void fft(const Processor *p, Complex *z) {
    Complex tmp[N];
    for(int k=0;k<3;k++){
        Complex *a=tmp+256*k;
        for(int i=0;i<256;i++) a[i]=z[3*p->rev[i]+k];
        for(int n=2;n<=256;n*=2){
            for(int base=0;base<256;base+=n){
                for(int j=0;j<n/2;j++){
                    int i=base+j;
                    Complex u=a[i],v=mul(a[i+n/2],p->roots[j*(N/n)]);
                    a[i]=(Complex){u.r+v.r,u.i+v.i};
                    a[i+n/2]=(Complex){u.r-v.r,u.i-v.i};
                }
            }
        }
    }
    for(int i=0;i<N;i++){
        int k=i%256;
        Complex u=tmp[k],v=mul(tmp[k+256],p->roots[i]),w=mul(tmp[k+512],p->roots[2*i%N]);
        z[i]=(Complex){u.r+v.r+w.r,u.i+v.i+w.i};
    }
}

static void keys(Processor *p,float *power,float *target) {
    for(int j=0;j<4;j++){
        float prev=power[0];
        for(int i=0;i<B;i++){
            float cur=power[i];
            power[i]=.25f*(prev+2*cur+power[i<B-1?i+1:i]);
            prev=cur;
        }
    }
    // Track the sixth highest bin in the voice band (about the 92nd percentile).
    float top[6]={0};
    for(int i=0;i<B;i++){
        power[i]=10*log10f(1e-10f+power[i]/profile[i]);
        if(i>=3 && i<64 && power[i]>top[5]){
            int k=5;
            while(k && top[k-1]<power[i]){top[k]=top[k-1];k--;}
            top[k]=power[i];
        }
    }
    float voice=top[5];
    for(int i=14;i>0;i--){
        p->history[i]=p->history[i-1];
        voice=fmaxf(voice,p->history[i]);
    }
    p->history[0]=top[5];
    float strength=22*(1-.68f*unit((voice-1)/16));
    for(int i=0;i<B;i++)
        target[i]=strength*unit((10-power[i])/13)*fmaxf(.12f,unit((62.5f*i-110)/400));
}

static void deess(float *power,float *target) {
    float lo=1e-12f,hi=1e-12f;
    for(int i=2;i<=60;i++) lo+=power[i];
    for(int i=77;i<192;i++) hi+=power[i];
    float db=10*log10f(hi/(384*384));
    float reduction=fminf(3.5f,fmaxf(0,(db+43)*.24f))*unit((10*log10f(hi/lo)+5)/9);
    for(int i=0;i<B;i++) target[i]=reduction*unit((62.5f*i-3400)/1800);
}

static void frame(Processor *p) {
    Complex z[N];
    float power[B],target[B];
    for(int i=0;i<N;i++) z[i]=(Complex){p->in[i]*p->window[i],0};
    fft(p,z);
    for(int i=0;i<B;i++) power[i]=z[i].r*z[i].r+z[i].i*z[i].i;
    if(p->speech) deess(power,target); else keys(p,power,target);
    float amount=.01f*atomic_load(&p->amount);
    for(int i=0;i<B;i++){
        float alpha=p->speech ? (target[i]>p->cut[i]?.68f:.20f) : (target[i]>p->cut[i]?.36f:.8f);
        p->cut[i]+=alpha*(target[i]-p->cut[i]);
        float gain=powf(10,-.05f*amount*p->cut[i]);
        z[i].r*=gain;
        z[i].i*=-gain;
        if(i && i<N/2) z[N-i]=(Complex){z[i].r,-z[i].i};
    }
    fft(p,z);
    memmove(p->out,p->out+H,(N-H)*sizeof(float));
    memset(p->out+N-H,0,H*sizeof(float));
    for(int i=0;i<N;i++) p->out[i]+=z[i].r*p->window[i]/(4*N);
    memmove(p->in,p->in+H,(N-H)*sizeof(float));
}

static void process(Processor *p,float *left,float *right,int count) {
    for(int i=0;i<count;i++){
        float x=right ? .5f*(left[i]+right[i]) : left[i];
        if(!p->speech){
            // 75 Hz Butterworth high-pass at 48 kHz.
            double y=.99308117*((double)x-2.0*p->x1+p->x2)+1.98611622*p->y1-.98621194*p->y2;
            p->x2=p->x1;p->x1=x;p->y2=p->y1;p->y1=fabs(y)<1e-25?0:y;
            x=p->y1;
        }
        p->in[N-H+p->pos]=x;
        left[i]=p->out[p->pos];
        if(right) right[i]=left[i];
        if(++p->pos==H){p->pos=0;frame(p);}
    }
}
