module Examples exposing (..)

--| comment: simple
{- Some comment -}

--| comment: multiple lines
{- 
    Some comment 
-}

--| import: simple
import Maybe

--| import: qual name
import Html.Attributes

--| import: alias
import Html.Attributes as A

--| import: exposing
import Html.Attributes exposing (Foo, foo, bar, baz)

--| import: exposing all
import Html.Attributes exposing (..)

--| import: exposing variants
import Html.Attributes exposing (Foo(..))

--| types: simple enum
type Foo = Bar | Baz

--| types: enum with extra data
type Foo = Bar | Baz Int

--| types: enum with type vars
type Foo a b = Bar a | Baz b

--| types: complex types
type Foo a b = Bar a (Dict.Dict String b) | Baz (List (Maybe a))

--| types: tuples
type Foo a = None | Single a | Double (a, a)

--| types: newtype 
type Foo a = Wrap a

--| types: record 
type Foo a = Wrap { foo = Int, bar = a }

--| types: extended record 
type Foo a = Wrap { a | foo = Int, bar = String }

--| types alias: simple 
type alias Foo = Bar

--| types alias: Complex
type alias Foo a = List (Dict Int (Int -> a -> Int))

--| value: simple
x = 42

--| value: new line
x = 
    42

--| function: simple
f x y = 42

--| function: variant
f (Wrap x) = 42

--| function: placeholder
f x _ = 42

--| function: tuple
f (x, y, _) = 42

--| function: record
f x {foo, bar} = 42

--| function: aliases
f (x as y) ({foo, bar} as r) = 42

--| expr: literals
x = 1
y = "string"
z = 3.14
w = """string"""

--| expr: function calls
x = foo 1 2
y = foo (foo 1 2) 2

--| expr: operators
x = 1 + 2
y = x / foo bar
y = 1 :: 2 :: 3 []
y = 1 + 2 > 3
z = foo bar |> baz |> blah
z = x > 1 && x < 10

--| type: type declaration
x : Int
x = 1 + 2

--| type: type declaration
map : (a -> b) -> List a -> List b
map = List.map

--| if: simple
res = if x then y else z

--| if: multiple lines
res = 
    if x then 
        y 
    else 
        z
res = 
    if x then y 
    else z

--| let: simple
res = let x = y in z x

--| let: multiple lines
res = 
    let 
        x = y
        y = z
    in 
    z x

--| case: simple
res = case x of () -> "Ok" 

--| case: new line
res = 
    case x of () -> "Ok" 

--| case: multiple lines
res = case x of 
    Just a -> "Ok"
    Nothing -> "Bad"

--| example: declaration
module Maybe exposing
  ( Maybe(..)
  , andThen
  , map, map2, map3, map4, map5
  , withDefault
  )

--| example: multi line variant
type Maybe a
    = Just a
    | Nothing