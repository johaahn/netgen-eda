#pragma once
namespace KIGFX { class COLOR4D {
public:
    double r=0,g=0,b=0,a=1;
    COLOR4D() {}
    COLOR4D(double R,double G,double B,double A) : r(R),g(G),b(B),a(A) {}
    bool operator==(const COLOR4D& o) const { return r==o.r&&g==o.g&&b==o.b&&a==o.a; }
    static COLOR4D UNSPECIFIED;
}; }

#define YELLOW KIGFX::COLOR4D(1,1,0,1)
#define RED KIGFX::COLOR4D(1,0,0,1)
#define WHITE KIGFX::COLOR4D(1,1,1,1)
#define BLACK KIGFX::COLOR4D(0,0,0,1)
#define BLUE KIGFX::COLOR4D(0,0,1,1)
#define GREEN KIGFX::COLOR4D(0,1,0,1)
#define LIGHTGRAY KIGFX::COLOR4D(0.7,0.7,0.7,1)
#define LIGHTGREEN KIGFX::COLOR4D(0.7,1,0.7,1)
#define LIGHTRED KIGFX::COLOR4D(1,0.7,0.7,1)
#define LIGHTYELLOW KIGFX::COLOR4D(1,1,0.7,1)
#define CYAN KIGFX::COLOR4D(0,1,1,1)
#define LIGHTBLUE KIGFX::COLOR4D(0.7,0.7,1,1)
#define LIGHTCYAN KIGFX::COLOR4D(0.7,1,1,1)
#define MAGENTA KIGFX::COLOR4D(1,0,1,1)
