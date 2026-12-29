#pragma once
#include <wx/string.h>
class wxPoint { public: int x=0, y=0; wxPoint(){} wxPoint(int a,int b):x(a),y(b){} };
class wxSize { public: int x=0, y=0; wxSize(){} wxSize(int a,int b):x(a),y(b){} int GetWidth() const {return x;} int GetHeight() const {return y;} };
class wxRect { public: int x=0,y=0,w=0,h=0; };
